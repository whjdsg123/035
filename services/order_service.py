from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from typing import Optional, List, Dict, Any
import uuid
import json

from models import Order, ServiceCategory, CustomerProfile, WorkerProfile, Review, Transaction, CustomerPreference, ServiceReport
from config import Config


class OrderService:
    def __init__(self, db_session: Session):
        self.db = db_session
    
    def generate_order_number(self) -> str:
        date_str = datetime.now().strftime('%Y%m%d')
        random_str = uuid.uuid4().hex[:6].upper()
        return f"HS{date_str}{random_str}"
    
    def create_order(self, customer_id: int, service_category_id: int,
                      scheduled_start_time: datetime, scheduled_end_time: datetime,
                      service_address: str, special_requirements: Optional[str] = None,
                      worker_id: Optional[int] = None) -> Order:
        service_category = self.db.query(ServiceCategory).filter(
            ServiceCategory.id == service_category_id,
            ServiceCategory.is_active == True
        ).first()
        if not service_category:
            raise ValueError("无效的服务品类")
        
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        if customer.is_blacklisted:
            raise ValueError("客户已被拉黑，无法下单")
        
        duration_hours = (scheduled_end_time - scheduled_start_time).total_seconds() / 3600
        if duration_hours <= 0:
            raise ValueError("结束时间必须晚于开始时间")
        
        if service_category.unit == 'hour':
            base_price = service_category.base_price * duration_hours
        else:
            base_price = service_category.base_price
        
        total_amount = base_price
        
        order = Order(
            order_number=self.generate_order_number(),
            customer_id=customer_id,
            worker_id=worker_id,
            service_category_id=service_category_id,
            status='pending',
            service_address=service_address,
            scheduled_start_time=scheduled_start_time,
            scheduled_end_time=scheduled_end_time,
            base_price=base_price,
            total_amount=total_amount,
            special_requirements=special_requirements
        )
        
        self.db.add(order)
        self.db.flush()
        
        self._collect_customer_preferences(customer_id, service_category_id, scheduled_start_time)
        
        return order
    
    def _collect_customer_preferences(self, customer_id: int, service_category_id: int, 
                                       scheduled_time: datetime):
        service_category = self.db.query(ServiceCategory).filter(
            ServiceCategory.id == service_category_id
        ).first()
        
        if service_category:
            existing = self.db.query(CustomerPreference).filter(
                CustomerPreference.customer_id == customer_id,
                CustomerPreference.preference_type == 'cleaning_type',
                CustomerPreference.value == service_category.name
            ).first()
            
            if not existing:
                preference = CustomerPreference(
                    customer_id=customer_id,
                    preference_type='cleaning_type',
                    value=service_category.name
                )
                self.db.add(preference)
        
        time_preference = None
        hour = scheduled_time.hour
        if 6 <= hour < 12:
            time_preference = 'morning'
        elif 12 <= hour < 18:
            time_preference = 'afternoon'
        else:
            time_preference = 'evening'
        
        existing_time = self.db.query(CustomerPreference).filter(
            CustomerPreference.customer_id == customer_id,
            CustomerPreference.preference_type == 'time_preference',
            CustomerPreference.value == time_preference
        ).first()
        
        if not existing_time:
            preference = CustomerPreference(
                customer_id=customer_id,
                preference_type='time_preference',
                value=time_preference
            )
            self.db.add(preference)
        
        weekday_preference = 'weekday' if scheduled_time.weekday() < 5 else 'weekend'
        existing_weekday = self.db.query(CustomerPreference).filter(
            CustomerPreference.customer_id == customer_id,
            CustomerPreference.preference_type == 'weekday_preference',
            CustomerPreference.value == weekday_preference
        ).first()
        
        if not existing_weekday:
            preference = CustomerPreference(
                customer_id=customer_id,
                preference_type='weekday_preference',
                value=weekday_preference
            )
            self.db.add(preference)
    
    def confirm_order(self, order_id: int) -> Order:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status != 'pending':
            raise ValueError(f"订单状态为{order.status}，无法确认")
        
        order.status = 'confirmed'
        return order
    
    def assign_worker(self, order_id: int, worker_id: int) -> Order:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status not in ['confirmed', 'assigned']:
            raise ValueError(f"订单状态为{order.status}，无法派单")
        
        worker = self.db.query(WorkerProfile).filter(WorkerProfile.id == worker_id).first()
        if not worker:
            raise ValueError("家政员不存在")
        
        if not worker.is_available:
            raise ValueError("该家政员不可用")
        
        if not worker.is_verified:
            raise ValueError("该家政员未通过认证")
        
        service_category = self.db.query(ServiceCategory).filter(
            ServiceCategory.id == order.service_category_id
        ).first()
        
        if service_category and service_category.min_skill_level:
            if worker.skill_level < service_category.min_skill_level:
                raise ValueError(f"该家政员技能等级不足，需要等级{service_category.min_skill_level}")
        
        conflicting_orders = self.db.query(Order).filter(
            Order.worker_id == worker_id,
            Order.status.in_(['assigned', 'in_progress']),
            Order.id != order_id
        ).all()
        
        for conflict in conflicting_orders:
            if not (order.scheduled_end_time <= conflict.scheduled_start_time or 
                    order.scheduled_start_time >= conflict.scheduled_end_time):
                raise ValueError("该家政员在该时间段已有订单")
        
        order.worker_id = worker_id
        order.status = 'assigned'
        
        return order
    
    def start_service(self, order_id: int) -> Order:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status != 'assigned':
            raise ValueError(f"订单状态为{order.status}，无法开始服务")
        
        order.status = 'in_progress'
        order.actual_start_time = datetime.utcnow()
        
        return order
    
    def complete_service(self, order_id: int, actual_end_time: Optional[datetime] = None,
                          additional_charges: Optional[float] = 0.0,
                          discount_amount: Optional[float] = 0.0) -> Order:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status != 'in_progress':
            raise ValueError(f"订单状态为{order.status}，无法完成服务")
        
        order.status = 'completed'
        order.actual_end_time = actual_end_time or datetime.utcnow()
        order.additional_charges = additional_charges
        order.discount_amount = discount_amount
        
        order.total_amount = order.base_price + additional_charges - discount_amount
        if order.total_amount < 0:
            order.total_amount = 0
        
        if order.worker_id:
            worker = self.db.query(WorkerProfile).filter(
                WorkerProfile.id == order.worker_id
            ).first()
            if worker:
                worker.completed_orders += 1
        
        return order
    
    def cancel_order(self, order_id: int, cancellation_reason: str,
                      cancelled_by: str = 'customer') -> Order:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status in ['completed', 'reviewed']:
            raise ValueError(f"订单状态为{order.status}，无法取消")
        
        order.status = 'cancelled'
        order.cancellation_reason = cancellation_reason
        order.cancelled_at = datetime.utcnow()
        
        return order
    
    def get_order_by_id(self, order_id: int) -> Optional[Order]:
        return self.db.query(Order).filter(Order.id == order_id).first()
    
    def get_order_by_number(self, order_number: str) -> Optional[Order]:
        return self.db.query(Order).filter(Order.order_number == order_number).first()
    
    def get_customer_orders(self, customer_id: int, status: Optional[str] = None,
                              limit: int = 20, offset: int = 0) -> List[Order]:
        query = self.db.query(Order).filter(Order.customer_id == customer_id)
        if status:
            query = query.filter(Order.status == status)
        return query.order_by(Order.created_at.desc()).offset(offset).limit(limit).all()
    
    def get_worker_orders(self, worker_id: int, status: Optional[str] = None,
                            limit: int = 20, offset: int = 0) -> List[Order]:
        query = self.db.query(Order).filter(Order.worker_id == worker_id)
        if status:
            query = query.filter(Order.status == status)
        return query.order_by(Order.created_at.desc()).offset(offset).limit(limit).all()
    
    def search_available_workers(self, service_category_id: int, 
                                   scheduled_start_time: datetime,
                                   scheduled_end_time: datetime) -> List[WorkerProfile]:
        service_category = self.db.query(ServiceCategory).filter(
            ServiceCategory.id == service_category_id
        ).first()
        
        if not service_category:
            return []
        
        query = self.db.query(WorkerProfile).filter(
            WorkerProfile.is_available == True,
            WorkerProfile.is_verified == True,
            WorkerProfile.skill_level >= service_category.min_skill_level
        )
        
        if service_category.requires_skill:
            from models import WorkerSkill
            query = query.join(WorkerSkill).filter(
                WorkerSkill.skill_name == service_category.requires_skill,
                WorkerSkill.is_certified == True
            )
        
        assigned_orders = self.db.query(Order).filter(
            Order.status.in_(['assigned', 'in_progress'])
        ).all()
        
        available_workers = []
        for worker in query.all():
            has_conflict = False
            for order in assigned_orders:
                if order.worker_id == worker.id:
                    if not (scheduled_end_time <= order.scheduled_start_time or 
                            scheduled_start_time >= order.scheduled_end_time):
                        has_conflict = True
                        break
            if not has_conflict:
                available_workers.append(worker)
        
        return available_workers
    
    def create_review(self, order_id: int, customer_id: int, worker_id: int,
                       rating: int, comment: Optional[str] = None) -> Review:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status not in ['completed', 'reviewed']:
            raise ValueError(f"订单状态为{order.status}，无法评价")
        
        if order.customer_id != customer_id:
            raise ValueError("只能评价自己的订单")
        
        if rating < 1 or rating > 5:
            raise ValueError("评分必须在1-5之间")
        
        existing_review = self.db.query(Review).filter(
            Review.order_id == order_id
        ).first()
        if existing_review:
            raise ValueError("该订单已评价")
        
        review = Review(
            order_id=order_id,
            customer_id=customer_id,
            worker_id=worker_id,
            rating=rating,
            comment=comment
        )
        
        self.db.add(review)
        self.db.flush()
        
        order.status = 'reviewed'
        
        self._update_worker_ratings(worker_id)
        
        return review
    
    def _update_worker_ratings(self, worker_id: int):
        from sqlalchemy import func
        
        result = self.db.query(
            func.count(Review.id).label('review_count'),
            func.avg(Review.rating).label('avg_rating')
        ).filter(
            Review.worker_id == worker_id,
            Review.is_approved == True
        ).first()
        
        if result:
            worker = self.db.query(WorkerProfile).filter(
                WorkerProfile.id == worker_id
            ).first()
            if worker:
                worker.average_rating = float(result.avg_rating or 0.0)
    
    def get_customer_preferences(self, customer_id: int) -> dict:
        preferences = self.db.query(CustomerPreference).filter(
            CustomerPreference.customer_id == customer_id
        ).all()
        
        result = {}
        for pref in preferences:
            if pref.preference_type not in result:
                result[pref.preference_type] = []
            result[pref.preference_type].append(pref.value)
        
        return result
    
    def reject_order(self, order_id: int, reason: str, rejected_by: str) -> Order:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status not in ['pending', 'confirmed', 'assigned']:
            raise ValueError(f"订单状态为{order.status}，无法拒单")
        
        order.status = 'rejected'
        order.cancellation_reason = reason
        order.cancelled_at = datetime.utcnow()
        
        return order
    
    def pause_service(self, order_id: int, reason: str, paused_by: str) -> Order:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status != 'in_progress':
            raise ValueError(f"订单状态为{order.status}，无法暂停")
        
        order.status = 'paused'
        order.internal_notes = f"{order.internal_notes or ''}\n[{paused_by} 暂停原因: {reason}]"
        
        return order
    
    def resume_service(self, order_id: int) -> Order:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status != 'paused':
            raise ValueError(f"订单状态为{order.status}，无法恢复")
        
        order.status = 'in_progress'
        
        return order
    
    def reschedule_order(self, order_id: int, 
                         new_start_time: datetime,
                         new_end_time: datetime,
                         rescheduled_by: str,
                         price_adjustment: Optional[float] = None) -> tuple:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status in ['completed', 'reviewed', 'cancelled', 'rejected']:
            raise ValueError(f"订单状态为{order.status}，无法改期")
        
        if new_end_time <= new_start_time:
            raise ValueError("结束时间必须晚于开始时间")
        
        old_start_time = order.scheduled_start_time
        old_end_time = order.scheduled_end_time
        
        service_category = self.db.query(ServiceCategory).filter(
            ServiceCategory.id == order.service_category_id
        ).first()
        
        old_duration = (old_end_time - old_start_time).total_seconds() / 3600
        new_duration = (new_end_time - new_start_time).total_seconds() / 3600
        
        old_price = order.base_price
        
        if service_category.unit == 'hour':
            new_base_price = service_category.base_price * new_duration
        else:
            new_base_price = service_category.base_price
        
        if price_adjustment is not None:
            new_total = new_base_price + price_adjustment + order.additional_charges - order.discount_amount
        else:
            new_total = new_base_price + order.additional_charges - order.discount_amount
        
        if new_total < 0:
            new_total = 0
        
        price_difference = new_total - order.total_amount
        
        order.scheduled_start_time = new_start_time
        order.scheduled_end_time = new_end_time
        order.base_price = new_base_price
        
        if price_difference > 0:
            order.total_amount = new_total
        
        return order, {
            'old_start_time': old_start_time,
            'old_end_time': old_end_time,
            'old_price': old_price,
            'new_price': new_base_price,
            'price_difference': price_difference,
            'rescheduled_by': rescheduled_by
        }
    
    def create_service_report(self, order_id: int, worker_id: int,
                               service_content: str,
                               service_start_time: Optional[datetime] = None,
                               service_end_time: Optional[datetime] = None,
                               work_performed: Optional[str] = None,
                               issues_encountered: Optional[str] = None,
                               recommendations: Optional[str] = None,
                               customer_present: bool = True,
                               additional_charges_reason: Optional[str] = None,
                               consumables_used: Optional[Dict[str, Any]] = None) -> ServiceReport:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status not in ['completed', 'reviewed']:
            raise ValueError(f"订单状态为{order.status}，无法创建服务报告")
        
        existing_report = self.db.query(ServiceReport).filter(
            ServiceReport.order_id == order_id
        ).first()
        if existing_report:
            raise ValueError("该订单已有服务报告")
        
        if order.worker_id != worker_id:
            raise ValueError("只有该订单的家政员可以创建服务报告")
        
        actual_duration = 0
        if service_start_time and service_end_time:
            actual_duration = int((service_end_time - service_start_time).total_seconds() / 60)
        
        report = ServiceReport(
            order_id=order_id,
            worker_id=worker_id,
            customer_id=order.customer_id,
            service_start_time=service_start_time,
            service_end_time=service_end_time,
            actual_duration_minutes=actual_duration,
            service_content=service_content,
            work_performed=work_performed,
            issues_encountered=issues_encountered,
            recommendations=recommendations,
            customer_present=customer_present,
            additional_charges_reason=additional_charges_reason,
            consumables_used=json.dumps(consumables_used, ensure_ascii=False) if consumables_used else None,
            status='draft'
        )
        
        self.db.add(report)
        self.db.flush()
        
        return report
    
    def submit_service_report(self, report_id: int) -> ServiceReport:
        report = self.db.query(ServiceReport).filter(ServiceReport.id == report_id).first()
        if not report:
            raise ValueError("服务报告不存在")
        
        if report.status != 'draft':
            raise ValueError(f"服务报告状态为{report.status}，无法提交")
        
        report.status = 'submitted'
        
        return report
    
    def approve_service_report(self, report_id: int, reviewer_id: int,
                                review_notes: Optional[str] = None) -> ServiceReport:
        report = self.db.query(ServiceReport).filter(ServiceReport.id == report_id).first()
        if not report:
            raise ValueError("服务报告不存在")
        
        if report.status != 'submitted':
            raise ValueError(f"服务报告状态为{report.status}，无法审核")
        
        report.status = 'approved'
        report.reviewed_by = reviewer_id
        report.review_notes = review_notes
        report.reviewed_at = datetime.utcnow()
        
        return report
    
    def reject_service_report(self, report_id: int, reviewer_id: int,
                               review_notes: str) -> ServiceReport:
        report = self.db.query(ServiceReport).filter(ServiceReport.id == report_id).first()
        if not report:
            raise ValueError("服务报告不存在")
        
        if report.status != 'submitted':
            raise ValueError(f"服务报告状态为{report.status}，无法审核")
        
        report.status = 'rejected'
        report.reviewed_by = reviewer_id
        report.review_notes = review_notes
        report.reviewed_at = datetime.utcnow()
        
        return report
    
    def get_service_report(self, report_id: int) -> Optional[ServiceReport]:
        return self.db.query(ServiceReport).filter(ServiceReport.id == report_id).first()
    
    def get_order_service_report(self, order_id: int) -> Optional[ServiceReport]:
        return self.db.query(ServiceReport).filter(ServiceReport.order_id == order_id).first()
    
    def get_worker_service_reports(self, worker_id: int, status: Optional[str] = None,
                                     limit: int = 50, offset: int = 0) -> List[ServiceReport]:
        query = self.db.query(ServiceReport).filter(ServiceReport.worker_id == worker_id)
        if status:
            query = query.filter(ServiceReport.status == status)
        return query.order_by(ServiceReport.created_at.desc()).offset(offset).limit(limit).all()
    
    def deduplicate_preferences(self, customer_id: int) -> int:
        from sqlalchemy import func
        
        preferences = self.db.query(
            CustomerPreference.preference_type,
            CustomerPreference.value,
            func.min(CustomerPreference.id).label('keep_id'),
            func.count(CustomerPreference.id).label('count')
        ).filter(
            CustomerPreference.customer_id == customer_id
        ).group_by(
            CustomerPreference.preference_type,
            CustomerPreference.value
        ).having(
            func.count(CustomerPreference.id) > 1
        ).all()
        
        removed_count = 0
        for pref in preferences:
            duplicates = self.db.query(CustomerPreference).filter(
                CustomerPreference.customer_id == customer_id,
                CustomerPreference.preference_type == pref.preference_type,
                CustomerPreference.value == pref.value,
                CustomerPreference.id != pref.keep_id
            ).all()
            
            for dup in duplicates:
                self.db.delete(dup)
                removed_count += 1
        
        self.db.flush()
        return removed_count
    
    def deduplicate_all_preferences(self) -> int:
        from sqlalchemy import func, distinct
        
        customer_ids = self.db.query(
            distinct(CustomerPreference.customer_id)
        ).all()
        
        total_removed = 0
        for (customer_id,) in customer_ids:
            total_removed += self.deduplicate_preferences(customer_id)
        
        return total_removed
