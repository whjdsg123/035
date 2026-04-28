import os
from datetime import timedelta

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'home-service-management-secret-key-2024'
    
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///home_service.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY') or 'jwt-secret-key-2024'
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=24)
    
    MAIL_SERVER = os.environ.get('MAIL_SERVER') or 'smtp.example.com'
    MAIL_PORT = int(os.environ.get('MAIL_PORT') or 587)
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS') is not False
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME') or 'admin@example.com'
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD') or 'password'
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER') or 'admin@example.com'
    
    STAR_RATING_THRESHOLDS = {
        2: {'min_reviews': 5, 'min_avg_rating': 4.0},
        3: {'min_reviews': 15, 'min_avg_rating': 4.2},
        4: {'min_reviews': 30, 'min_avg_rating': 4.5},
        5: {'min_reviews': 50, 'min_avg_rating': 4.8}
    }
    
    REVIEW_DUPLICATE_THRESHOLD = 0.85
    
    NOTIFICATION_REMINDER_HOURS = 24
    RESCHEDULE_NOTIFICATION_HOURS = 4
    
    SERVICE_CATEGORIES = [
        {'name': '日常保洁', 'description': '家庭日常清洁服务', 'base_price': 50.0, 'unit': 'hour', 'requires_skill': 'basic_cleaning', 'min_skill_level': 1},
        {'name': '深度保洁', 'description': '家庭深度清洁服务', 'base_price': 80.0, 'unit': 'hour', 'requires_skill': 'deep_cleaning', 'min_skill_level': 2},
        {'name': '开荒保洁', 'description': '新房开荒清洁服务', 'base_price': 120.0, 'unit': 'hour', 'requires_skill': 'deep_cleaning', 'min_skill_level': 2},
        {'name': '月嫂服务', 'description': '专业月嫂护理服务', 'base_price': 200.0, 'unit': 'day', 'requires_skill': 'maternity_care', 'min_skill_level': 3},
        {'name': '育儿嫂服务', 'description': '专业育儿嫂服务', 'base_price': 150.0, 'unit': 'day', 'requires_skill': 'child_care', 'min_skill_level': 3},
        {'name': '老人护理', 'description': '专业老人护理服务', 'base_price': 120.0, 'unit': 'day', 'requires_skill': 'elderly_care', 'min_skill_level': 3},
        {'name': '家电清洗', 'description': '家电清洁服务', 'base_price': 100.0, 'unit': 'time', 'requires_skill': 'appliance_cleaning', 'min_skill_level': 2}
    ]
    
    EQUIPMENT_TYPES = [
        {'name': '普通吸尘器', 'equipment_type': 'vacuum_cleaner', 'min_skill_level': 1},
        {'name': '高端吸尘器', 'equipment_type': 'premium_vacuum', 'min_skill_level': 2},
        {'name': '高温蒸汽机', 'equipment_type': 'steam_cleaner', 'min_skill_level': 3},
        {'name': '地毯清洗机', 'equipment_type': 'carpet_cleaner', 'min_skill_level': 2},
        {'name': '高压水枪', 'equipment_type': 'pressure_washer', 'min_skill_level': 2}
    ]
    
    BALANCE_LOCK_EXPIRE_HOURS = 24
    
    REFUND_REQUEST_DAYS_LIMIT = 7
    
    EMAIL_RETRY_INTERVALS = [5, 15, 60]
    
    SERVICE_REPORT_DUE_HOURS = 24
