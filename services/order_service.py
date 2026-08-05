from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from typing import Optional, List
import uuid

from models import Order, ServiceCategory, CustomerProfile, WorkerProfile, Review, Transaction, CustomerPreference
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
