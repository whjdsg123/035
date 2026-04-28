from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Float, Text, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship

Base = declarative_base()


class User(Base):
    __tablename__ = 'users'
    
    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False)  # customer, worker, manager, admin
    name = Column(String(100), nullable=False)
    phone = Column(String(20))
    email = Column(String(100))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    customer_profile = relationship("CustomerProfile", back_populates="user", uselist=False)
    worker_profile = relationship("WorkerProfile", back_populates="user", uselist=False)


class CustomerProfile(Base):
    __tablename__ = 'customer_profiles'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), unique=True, nullable=False)
    address = Column(String(255))
    balance = Column(Float, default=0.0)  # 预存款余额
    frozen_balance = Column(Float, default=0.0)  # 冻结金额
    total_spent = Column(Float, default=0.0)
    is_blacklisted = Column(Boolean, default=False)
    
    # Relationships
    user = relationship("User", back_populates="customer_profile")
    orders = relationship("Order", back_populates="customer")
    preferences = relationship("CustomerPreference", back_populates="customer")


class CustomerPreference(Base):
    __tablename__ = 'customer_preferences'
    
    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey('customer_profiles.id'), nullable=False)
    preference_type = Column(String(50), nullable=False)  # cleaning_type, time_preference, worker_gender, etc.
    value = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    customer = relationship("CustomerProfile", back_populates="preferences")


class WorkerProfile(Base):
    __tablename__ = 'worker_profiles'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), unique=True, nullable=False)
    worker_type = Column(String(50), nullable=False)  # cleaner, babysitter, elderly_care, etc.
    skill_level = Column(Integer, default=1)  # 1-5, 影响可预约的设备等级
    star_rating = Column(Integer, default=1)  # 星级 1-5
    total_orders = Column(Integer, default=0)
    completed_orders = Column(Integer, default=0)
    average_rating = Column(Float, default=0.0)
    is_available = Column(Boolean, default=True)
    is_verified = Column(Boolean, default=False)
    joined_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    user = relationship("User", back_populates="worker_profile")
    orders = relationship("Order", back_populates="worker")
    star_applications = relationship("StarApplication", back_populates="worker")
    skills = relationship("WorkerSkill", back_populates="worker")


class WorkerSkill(Base):
    __tablename__ = 'worker_skills'
    
    id = Column(Integer, primary_key=True)
    worker_id = Column(Integer, ForeignKey('worker_profiles.id'), nullable=False)
    skill_name = Column(String(100), nullable=False)  # vacuum_cleaner, steam_cleaner, etc.
    skill_level = Column(Integer, default=1)  # 1-5
    is_certified = Column(Boolean, default=False)
    certified_at = Column(DateTime)
    
    # Relationships
    worker = relationship("WorkerProfile", back_populates="skills")


class ServiceCategory(Base):
    __tablename__ = 'service_categories'
    
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    description = Column(Text)
    base_price = Column(Float, nullable=False)
    unit = Column(String(20), default='hour')  # hour, time, etc.
    requires_skill = Column(String(100))  # 需要的技能
    min_skill_level = Column(Integer, default=1)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    orders = relationship("Order", back_populates="service_category")


class Order(Base):
    __tablename__ = 'orders'
    
    id = Column(Integer, primary_key=True)
    order_number = Column(String(20), unique=True, nullable=False)
    customer_id = Column(Integer, ForeignKey('customer_profiles.id'), nullable=False)
    worker_id = Column(Integer, ForeignKey('worker_profiles.id'))
    service_category_id = Column(Integer, ForeignKey('service_categories.id'), nullable=False)
    
    status = Column(String(20), default='pending')  # pending, confirmed, assigned, in_progress, paused, rejected, completed, cancelled, reviewed
    service_address = Column(String(255), nullable=False)
    scheduled_start_time = Column(DateTime, nullable=False)
    scheduled_end_time = Column(DateTime, nullable=False)
    actual_start_time = Column(DateTime)
    actual_end_time = Column(DateTime)
    
    base_price = Column(Float, nullable=False)
    additional_charges = Column(Float, default=0.0)
    discount_amount = Column(Float, default=0.0)
    total_amount = Column(Float, nullable=False)
    frozen_amount = Column(Float, default=0.0)
    actual_paid = Column(Float, default=0.0)
    
    special_requirements = Column(Text)
    internal_notes = Column(Text)
    cancellation_reason = Column(Text)
    cancelled_at = Column(DateTime)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    customer = relationship("CustomerProfile", back_populates="orders")
    worker = relationship("WorkerProfile", back_populates="orders")
    service_category = relationship("ServiceCategory", back_populates="orders")
    reviews = relationship("Review", back_populates="order")
    equipment_reservations = relationship("EquipmentReservation", back_populates="order")
    transactions = relationship("Transaction", back_populates="order")


class Review(Base):
    __tablename__ = 'reviews'
    
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey('orders.id'), nullable=False)
    customer_id = Column(Integer, ForeignKey('customer_profiles.id'), nullable=False)
    worker_id = Column(Integer, ForeignKey('worker_profiles.id'), nullable=False)
    
    rating = Column(Integer, nullable=False)  # 1-5
    comment = Column(Text)
    is_verified = Column(Boolean, default=False)  # 是否经过系统查重
    is_duplicate = Column(Boolean, default=False)
    duplicate_similarity = Column(Float, default=0.0)
    is_approved = Column(Boolean, default=False)  # 经理审核通过
    reviewed_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    order = relationship("Order", back_populates="reviews")


class StarApplication(Base):
    __tablename__ = 'star_applications'
    
    id = Column(Integer, primary_key=True)
    worker_id = Column(Integer, ForeignKey('worker_profiles.id'), nullable=False)
    current_star = Column(Integer, nullable=False)
    requested_star = Column(Integer, nullable=False)
    review_count = Column(Integer, default=0)
    average_rating = Column(Float, default=0.0)
    
    status = Column(String(20), default='pending')  # pending, approved, rejected
    reviewer_id = Column(Integer, ForeignKey('users.id'))
    review_notes = Column(Text)
    reviewed_at = Column(DateTime)
    
    submitted_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    worker = relationship("WorkerProfile", back_populates="star_applications")


class Equipment(Base):
    __tablename__ = 'equipment'
    
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    equipment_type = Column(String(50), nullable=False)  # vacuum_cleaner, steam_cleaner, etc.
    serial_number = Column(String(50), unique=True, nullable=False)
    qr_code = Column(String(255), unique=True)  # 二维码标识
    
    min_skill_level = Column(Integer, default=1)  # 最低技能等级要求
    status = Column(String(20), default='available')  # available, in_use, maintenance, reserved
    location = Column(String(100))
    
    purchase_date = Column(DateTime)
    last_maintenance_date = Column(DateTime)
    next_maintenance_date = Column(DateTime)
    
    total_usage_hours = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    reservations = relationship("EquipmentReservation", back_populates="equipment")
    usage_records = relationship("EquipmentUsage", back_populates="equipment")


class EquipmentReservation(Base):
    __tablename__ = 'equipment_reservations'
    
    id = Column(Integer, primary_key=True)
    equipment_id = Column(Integer, ForeignKey('equipment.id'), nullable=False)
    order_id = Column(Integer, ForeignKey('orders.id'), nullable=False)
    worker_id = Column(Integer, ForeignKey('worker_profiles.id'), nullable=False)
    
    reserved_start_time = Column(DateTime, nullable=False)
    reserved_end_time = Column(DateTime, nullable=False)
    
    status = Column(String(20), default='reserved')  # reserved, in_use, completed, cancelled
    qr_scanned_at = Column(DateTime)  # 扫码开机时间
    
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    equipment = relationship("Equipment", back_populates="reservations")
    order = relationship("Order", back_populates="equipment_reservations")


class EquipmentUsage(Base):
    __tablename__ = 'equipment_usage'
    
    id = Column(Integer, primary_key=True)
    equipment_id = Column(Integer, ForeignKey('equipment.id'), nullable=False)
    reservation_id = Column(Integer, ForeignKey('equipment_reservations.id'))
    worker_id = Column(Integer, ForeignKey('worker_profiles.id'), nullable=False)
    order_id = Column(Integer, ForeignKey('orders.id'))
    
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime)
    duration_minutes = Column(Integer, default=0)
    
    consumables_used = Column(Text)  # JSON格式记录耗材消耗
    notes = Column(Text)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    equipment = relationship("Equipment", back_populates="usage_records")


class Transaction(Base):
    __tablename__ = 'transactions'
    
    id = Column(Integer, primary_key=True)
    transaction_number = Column(String(20), unique=True, nullable=False)
    customer_id = Column(Integer, ForeignKey('customer_profiles.id'), nullable=False)
    order_id = Column(Integer, ForeignKey('orders.id'))
    
    transaction_type = Column(String(20), nullable=False)  # deposit, freeze, charge, refund, unfreeze
    amount = Column(Float, nullable=False)
    balance_before = Column(Float, nullable=False)
    balance_after = Column(Float, nullable=False)
    
    description = Column(Text)
    reference_number = Column(String(50))
    
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    order = relationship("Order", back_populates="transactions")


class Message(Base):
    __tablename__ = 'messages'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    
    message_type = Column(String(50), nullable=False)  # notification, reminder, system
    title = Column(String(255), nullable=False)
    content = Column(Text, nullable=False)
    
    is_read = Column(Boolean, default=False)
    read_at = Column(DateTime)
    is_email_sent = Column(Boolean, default=False)
    email_sent_at = Column(DateTime)
    
    email_retry_count = Column(Integer, default=0)
    email_max_retries = Column(Integer, default=3)
    email_last_error = Column(Text)
    next_retry_at = Column(DateTime)
    
    related_order_id = Column(Integer, ForeignKey('orders.id'))
    related_type = Column(String(50))  # appointment, reschedule, service_report, etc.
    
    scheduled_send_time = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)


class TodoItem(Base):
    __tablename__ = 'todo_items'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    assignee_id = Column(Integer, ForeignKey('users.id'))
    
    title = Column(String(255), nullable=False)
    description = Column(Text)
    priority = Column(String(20), default='medium')  # high, medium, low
    
    related_order_id = Column(Integer, ForeignKey('orders.id'))
    related_type = Column(String(50))
    
    status = Column(String(20), default='pending')  # pending, in_progress, completed, cancelled
    due_date = Column(DateTime)
    
    completed_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)


class ServiceReport(Base):
    __tablename__ = 'service_reports'
    
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey('orders.id'), nullable=False, unique=True)
    worker_id = Column(Integer, ForeignKey('worker_profiles.id'), nullable=False)
    customer_id = Column(Integer, ForeignKey('customer_profiles.id'), nullable=False)
    
    service_start_time = Column(DateTime)
    service_end_time = Column(DateTime)
    actual_duration_minutes = Column(Integer, default=0)
    
    service_content = Column(Text, nullable=False)
    work_performed = Column(Text)
    issues_encountered = Column(Text)
    recommendations = Column(Text)
    
    customer_present = Column(Boolean, default=True)
    customer_signature = Column(Text)
    
    additional_charges_reason = Column(Text)
    consumables_used = Column(Text)
    
    status = Column(String(20), default='draft')  # draft, submitted, approved, rejected
    reviewed_by = Column(Integer, ForeignKey('users.id'))
    review_notes = Column(Text)
    reviewed_at = Column(DateTime)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class BalanceLock(Base):
    __tablename__ = 'balance_locks'
    
    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey('customer_profiles.id'), nullable=False)
    order_id = Column(Integer, ForeignKey('orders.id'), unique=True, nullable=False)
    
    lock_token = Column(String(64), unique=True, nullable=False)
    amount = Column(Float, nullable=False)
    
    status = Column(String(20), default='active')  # active, released, expired
    acquired_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    released_at = Column(DateTime)
    
    version = Column(Integer, default=1)


class RefundRequest(Base):
    __tablename__ = 'refund_requests'
    
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey('orders.id'), nullable=False)
    customer_id = Column(Integer, ForeignKey('customer_profiles.id'), nullable=False)
    
    refund_amount = Column(Float, nullable=False)
    refund_reason = Column(Text, nullable=False)
    evidence_urls = Column(Text)
    
    status = Column(String(20), default='pending')  # pending, approved, rejected, processing, completed
    reviewer_id = Column(Integer, ForeignKey('users.id'))
    review_notes = Column(Text)
    reviewed_at = Column(DateTime)
    
    transaction_id = Column(Integer, ForeignKey('transactions.id'))
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AuditLog(Base):
    __tablename__ = 'audit_logs'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    user_role = Column(String(20))
    
    action = Column(String(100), nullable=False)
    resource_type = Column(String(50))
    resource_id = Column(Integer)
    
    old_values = Column(Text)
    new_values = Column(Text)
    
    ip_address = Column(String(50))
    user_agent = Column(String(255))
    
    request_path = Column(String(255))
    request_method = Column(String(10))
    
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
