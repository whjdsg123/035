from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from typing import Optional, List, Dict
import json

from models import Equipment, EquipmentReservation, EquipmentUsage, WorkerProfile, Order, WorkerSkill
from config import Config


class EquipmentService:
    def __init__(self, db_session: Session):
        self.db = db_session
    
    def get_available_equipment(self, equipment_type: Optional[str] = None,
                                  min_skill_level: Optional[int] = None) -> List[Equipment]:
        query = self.db.query(Equipment).filter(Equipment.status == 'available')
        
        if equipment_type:
            query = query.filter(Equipment.equipment_type == equipment_type)
        
        if min_skill_level:
            query = query.filter(Equipment.min_skill_level <= min_skill_level)
        
        return query.all()
    
    def check_worker_skill(self, worker_id: int, equipment_id: int) -> tuple:
        worker = self.db.query(WorkerProfile).filter(
            WorkerProfile.id == worker_id
        ).first()
        if not worker:
            raise ValueError("家政员不存在")
        
        equipment = self.db.query(Equipment).filter(
            Equipment.id == equipment_id
        ).first()
        if not equipment:
            raise ValueError("设备不存在")
        
        if worker.skill_level >= equipment.min_skill_level:
            return True, worker.skill_level
        
        from models import WorkerSkill
        worker_skill = self.db.query(WorkerSkill).filter(
            WorkerSkill.worker_id == worker_id,
            WorkerSkill.skill_name == equipment.equipment_type,
            WorkerSkill.is_certified == True,
            WorkerSkill.skill_level >= equipment.min_skill_level
        ).first()
        
        if worker_skill:
            return True, worker_skill.skill_level
        
        return False, worker.skill_level
    
    def reserve_equipment(self, equipment_id: int, order_id: int, worker_id: int,
                           reserved_start_time: datetime, reserved_end_time: datetime) -> EquipmentReservation:
        equipment = self.db.query(Equipment).filter(
            Equipment.id == equipment_id
        ).first()
        if not equipment:
            raise ValueError("设备不存在")
        
        if equipment.status == 'maintenance':
            raise ValueError("该设备正在维护中，无法预约")
        
        has_skill, current_skill = self.check_worker_skill(worker_id, equipment_id)
        if not has_skill:
            raise ValueError(f"家政员技能等级不足，需要等级{equipment.min_skill_level}，当前等级{current_skill}")
        
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.worker_id != worker_id:
            raise ValueError("该订单不属于此家政员")
        
        if reserved_end_time <= reserved_start_time:
            raise ValueError("结束时间必须晚于开始时间")
        
        conflicting_reservations = self.db.query(EquipmentReservation).filter(
            EquipmentReservation.equipment_id == equipment_id,
            EquipmentReservation.status.in_(['reserved', 'in_use'])
        ).all()
        
        for conflict in conflicting_reservations:
            if not (reserved_end_time <= conflict.reserved_start_time or 
                    reserved_start_time >= conflict.reserved_end_time):
                raise ValueError("该设备在该时间段已被预约")
        
        reservation = EquipmentReservation(
            equipment_id=equipment_id,
            order_id=order_id,
            worker_id=worker_id,
            reserved_start_time=reserved_start_time,
            reserved_end_time=reserved_end_time,
            status='reserved'
        )
        
        equipment.status = 'reserved'
        
        self.db.add(reservation)
        self.db.flush()
        
        return reservation
    
    def scan_qr_and_start(self, qr_code: str, worker_id: int) -> tuple:
        equipment = self.db.query(Equipment).filter(
            Equipment.qr_code == qr_code
        ).first()
        if not equipment:
            raise ValueError("无效的二维码")
        
        reservation = self.db.query(EquipmentReservation).filter(
            EquipmentReservation.equipment_id == equipment.id,
            EquipmentReservation.worker_id == worker_id,
            EquipmentReservation.status == 'reserved'
        ).first()
        
        if not reservation:
            raise ValueError("该设备未被当前家政员预约")
        
        now = datetime.utcnow()
        
        if now < reservation.reserved_start_time:
            raise ValueError("未到预约时间")
        
        if now > reservation.reserved_end_time + timedelta(hours=1):
            raise ValueError("预约已过期")
        
        reservation.status = 'in_use'
        reservation.qr_scanned_at = now
        
        equipment.status = 'in_use'
        
        usage = EquipmentUsage(
            equipment_id=equipment.id,
            reservation_id=reservation.id,
            worker_id=worker_id,
            order_id=reservation.order_id,
            start_time=now
        )
        
        self.db.add(usage)
        self.db.flush()
        
        return reservation, usage
    
    def finish_equipment_usage(self, reservation_id: int, 
                                consumables_used: Optional[Dict] = None,
                                notes: Optional[str] = None) -> EquipmentUsage:
        reservation = self.db.query(EquipmentReservation).filter(
            EquipmentReservation.id == reservation_id
        ).first()
        if not reservation:
            raise ValueError("预约记录不存在")
        
        if reservation.status != 'in_use':
            raise ValueError(f"设备状态为{reservation.status}，无法结束使用")
        
        usage = self.db.query(EquipmentUsage).filter(
            EquipmentUsage.reservation_id == reservation_id
        ).order_by(EquipmentUsage.start_time.desc()).first()
        
        if not usage:
            raise ValueError("未找到使用记录")
        
        now = datetime.utcnow()
        usage.end_time = now
        
        if usage.start_time:
            duration = (now - usage.start_time).total_seconds() / 60
            usage.duration_minutes = int(duration)
        
        if consumables_used:
            usage.consumables_used = json.dumps(consumables_used, ensure_ascii=False)
        
        usage.notes = notes
        
        equipment = self.db.query(Equipment).filter(
            Equipment.id == reservation.equipment_id
        ).first()
        if equipment and usage.duration_minutes:
            equipment.total_usage_hours += usage.duration_minutes / 60
        
        reservation.status = 'completed'
        
        if equipment:
            equipment.status = 'available'
        
        self.db.flush()
        
        return usage
    
    def get_equipment_reservations(self, equipment_id: int, 
                                     status: Optional[str] = None,
                                     limit: int = 50, offset: int = 0) -> List[EquipmentReservation]:
        query = self.db.query(EquipmentReservation).filter(
            EquipmentReservation.equipment_id == equipment_id
        )
        if status:
            query = query.filter(EquipmentReservation.status == status)
        return query.order_by(EquipmentReservation.reserved_start_time.desc()).offset(offset).limit(limit).all()
    
    def get_worker_reservations(self, worker_id: int, 
                                  status: Optional[str] = None,
                                  limit: int = 50, offset: int = 0) -> List[EquipmentReservation]:
        query = self.db.query(EquipmentReservation).filter(
            EquipmentReservation.worker_id == worker_id
        )
        if status:
            query = query.filter(EquipmentReservation.status == status)
        return query.order_by(EquipmentReservation.reserved_start_time.desc()).offset(offset).limit(limit).all()
    
    def get_order_reservations(self, order_id: int) -> List[EquipmentReservation]:
        return self.db.query(EquipmentReservation).filter(
            EquipmentReservation.order_id == order_id
        ).all()
    
    def get_equipment_status(self, equipment_id: int) -> dict:
        equipment = self.db.query(Equipment).filter(
            Equipment.id == equipment_id
        ).first()
        if not equipment:
            raise ValueError("设备不存在")
        
        current_reservation = self.db.query(EquipmentReservation).filter(
            EquipmentReservation.equipment_id == equipment_id,
            EquipmentReservation.status.in_(['reserved', 'in_use'])
        ).first()
        
        return {
            'equipment_id': equipment.id,
            'name': equipment.name,
            'equipment_type': equipment.equipment_type,
            'serial_number': equipment.serial_number,
            'status': equipment.status,
            'min_skill_level': equipment.min_skill_level,
            'location': equipment.location,
            'total_usage_hours': round(equipment.total_usage_hours, 2),
            'current_reservation': {
                'id': current_reservation.id,
                'worker_id': current_reservation.worker_id,
                'order_id': current_reservation.order_id,
                'status': current_reservation.status,
                'start_time': current_reservation.reserved_start_time,
                'end_time': current_reservation.reserved_end_time
            } if current_reservation else None
        }
    
    def set_equipment_maintenance(self, equipment_id: int, 
                                   last_maintenance_date: Optional[datetime] = None,
                                   next_maintenance_date: Optional[datetime] = None) -> Equipment:
        equipment = self.db.query(Equipment).filter(
            Equipment.id == equipment_id
        ).first()
        if not equipment:
            raise ValueError("设备不存在")
        
        if last_maintenance_date:
            equipment.last_maintenance_date = last_maintenance_date
        if next_maintenance_date:
            equipment.next_maintenance_date = next_maintenance_date
        
        self.db.flush()
        
        return equipment
    
    def cancel_reservation(self, reservation_id: int, 
                            reason: Optional[str] = None) -> EquipmentReservation:
        reservation = self.db.query(EquipmentReservation).filter(
            EquipmentReservation.id == reservation_id
        ).first()
        if not reservation:
            raise ValueError("预约记录不存在")
        
        if reservation.status not in ['reserved', 'in_use']:
            raise ValueError(f"预约状态为{reservation.status}，无法取消")
        
        if reservation.status == 'in_use':
            usage = self.db.query(EquipmentUsage).filter(
                EquipmentUsage.reservation_id == reservation_id
            ).order_by(EquipmentUsage.start_time.desc()).first()
            if usage and not usage.end_time:
                now = datetime.utcnow()
                usage.end_time = now
                if usage.start_time:
                    duration = (now - usage.start_time).total_seconds() / 60
                    usage.duration_minutes = int(duration)
        
        reservation.status = 'cancelled'
        
        equipment = self.db.query(Equipment).filter(
            Equipment.id == reservation.equipment_id
        ).first()
        if equipment:
            equipment.status = 'available'
        
        self.db.flush()
        
        return reservation
    
    def get_usage_history(self, equipment_id: int, 
                           limit: int = 50, offset: int = 0) -> List[EquipmentUsage]:
        return self.db.query(EquipmentUsage).filter(
            EquipmentUsage.equipment_id == equipment_id
        ).order_by(EquipmentUsage.start_time.desc()).offset(offset).limit(limit).all()
    
    def get_worker_usage_history(self, worker_id: int, 
                                   limit: int = 50, offset: int = 0) -> List[EquipmentUsage]:
        return self.db.query(EquipmentUsage).filter(
            EquipmentUsage.worker_id == worker_id
        ).order_by(EquipmentUsage.start_time.desc()).offset(offset).limit(limit).all()
    
    def check_equipment_conflict_db(self, equipment_id: int,
                                     start_time: datetime,
                                     end_time: datetime,
                                     exclude_reservation_id: Optional[int] = None) -> bool:
        from sqlalchemy import and_, or_
        
        query = self.db.query(EquipmentReservation).filter(
            EquipmentReservation.equipment_id == equipment_id,
            EquipmentReservation.status.in_(['reserved', 'in_use'])
        )
        
        if exclude_reservation_id:
            query = query.filter(EquipmentReservation.id != exclude_reservation_id)
        
        conflict = query.filter(
            or_(
                and_(
                    EquipmentReservation.reserved_start_time < end_time,
                    EquipmentReservation.reserved_end_time > start_time
                ),
                and_(
                    EquipmentReservation.reserved_start_time >= start_time,
                    EquipmentReservation.reserved_start_time < end_time
                ),
                and_(
                    EquipmentReservation.reserved_end_time > start_time,
                    EquipmentReservation.reserved_end_time <= end_time
                )
            )
        ).first()
        
        return conflict is not None
    
    def get_available_equipment_for_time(self, start_time: datetime,
                                           end_time: datetime,
                                           equipment_type: Optional[str] = None,
                                           min_skill_level: Optional[int] = None) -> List[Equipment]:
        from sqlalchemy import and_, or_
        
        subquery = self.db.query(EquipmentReservation.equipment_id).filter(
            EquipmentReservation.status.in_(['reserved', 'in_use']),
            or_(
                and_(
                    EquipmentReservation.reserved_start_time < end_time,
                    EquipmentReservation.reserved_end_time > start_time
                ),
                and_(
                    EquipmentReservation.reserved_start_time >= start_time,
                    EquipmentReservation.reserved_start_time < end_time
                ),
                and_(
                    EquipmentReservation.reserved_end_time > start_time,
                    EquipmentReservation.reserved_end_time <= end_time
                )
            )
        ).subquery()
        
        query = self.db.query(Equipment).filter(
            Equipment.id.not_in(subquery),
            Equipment.status.in_(['available', 'reserved'])
        )
        
        if equipment_type:
            query = query.filter(Equipment.equipment_type == equipment_type)
        
        if min_skill_level:
            query = query.filter(Equipment.min_skill_level <= min_skill_level)
        
        return query.all()
    
    def reserve_equipment_optimized(self, equipment_id: int, order_id: int, worker_id: int,
                                     reserved_start_time: datetime, 
                                     reserved_end_time: datetime) -> EquipmentReservation:
        equipment = self.db.query(Equipment).filter(
            Equipment.id == equipment_id
        ).first()
        if not equipment:
            raise ValueError("设备不存在")
        
        if equipment.status == 'maintenance':
            raise ValueError("该设备正在维护中，无法预约")
        
        has_skill, current_skill = self.check_worker_skill(worker_id, equipment_id)
        if not has_skill:
            raise ValueError(f"家政员技能等级不足，需要等级{equipment.min_skill_level}，当前等级{current_skill}")
        
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.worker_id != worker_id:
            raise ValueError("该订单不属于此家政员")
        
        if reserved_end_time <= reserved_start_time:
            raise ValueError("结束时间必须晚于开始时间")
        
        if self.check_equipment_conflict_db(equipment_id, reserved_start_time, reserved_end_time):
            raise ValueError("该设备在该时间段已被预约")
        
        reservation = EquipmentReservation(
            equipment_id=equipment_id,
            order_id=order_id,
            worker_id=worker_id,
            reserved_start_time=reserved_start_time,
            reserved_end_time=reserved_end_time,
            status='reserved'
        )
        
        equipment.status = 'reserved'
        
        self.db.add(reservation)
        self.db.flush()
        
        return reservation
