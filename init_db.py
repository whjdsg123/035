from datetime import datetime
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from models import Base, ServiceCategory, Equipment, User, WorkerProfile, CustomerProfile
from config import Config
import hashlib


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def init_database():
    engine = create_engine(Config.SQLALCHEMY_DATABASE_URI)
    Base.metadata.create_all(engine)
    
    Session = sessionmaker(bind=engine)
    session = Session()
    
    try:
        if session.query(ServiceCategory).count() == 0:
            for category in Config.SERVICE_CATEGORIES:
                service = ServiceCategory(
                    name=category['name'],
                    description=category['description'],
                    base_price=category['base_price'],
                    unit=category['unit'],
                    requires_skill=category['requires_skill'],
                    min_skill_level=category['min_skill_level']
                )
                session.add(service)
            print("服务品类已初始化")
        
        if session.query(Equipment).count() == 0:
            equipment_list = [
                {'name': '普通吸尘器-001', 'equipment_type': 'vacuum_cleaner', 'serial_number': 'VC-2024-001', 'min_skill_level': 1, 'location': '仓库A-01'},
                {'name': '普通吸尘器-002', 'equipment_type': 'vacuum_cleaner', 'serial_number': 'VC-2024-002', 'min_skill_level': 1, 'location': '仓库A-02'},
                {'name': '高端吸尘器-001', 'equipment_type': 'premium_vacuum', 'serial_number': 'PV-2024-001', 'min_skill_level': 2, 'location': '仓库A-03'},
                {'name': '高温蒸汽机-001', 'equipment_type': 'steam_cleaner', 'serial_number': 'SC-2024-001', 'min_skill_level': 3, 'location': '仓库B-01'},
                {'name': '高温蒸汽机-002', 'equipment_type': 'steam_cleaner', 'serial_number': 'SC-2024-002', 'min_skill_level': 3, 'location': '仓库B-02'},
                {'name': '地毯清洗机-001', 'equipment_type': 'carpet_cleaner', 'serial_number': 'CC-2024-001', 'min_skill_level': 2, 'location': '仓库B-03'},
                {'name': '高压水枪-001', 'equipment_type': 'pressure_washer', 'serial_number': 'PW-2024-001', 'min_skill_level': 2, 'location': '仓库C-01'}
            ]
            for eq in equipment_list:
                equipment = Equipment(
                    name=eq['name'],
                    equipment_type=eq['equipment_type'],
                    serial_number=eq['serial_number'],
                    qr_code=f"QR-{eq['serial_number']}",
                    min_skill_level=eq['min_skill_level'],
                    location=eq['location']
                )
                session.add(equipment)
            print("设备已初始化")
        
        if session.query(User).filter_by(role='admin').count() == 0:
            admin_user = User(
                username='admin',
                password_hash=hash_password('admin123'),
                role='admin',
                name='系统管理员',
                phone='13800138000',
                email='admin@homeservice.com'
            )
            session.add(admin_user)
            print("管理员账户已创建")
        
        if session.query(User).filter_by(role='manager').count() == 0:
            manager_user = User(
                username='manager',
                password_hash=hash_password('manager123'),
                role='manager',
                name='张经理',
                phone='13800138001',
                email='manager@homeservice.com'
            )
            session.add(manager_user)
            print("经理账户已创建")
        
        session.commit()
        print("数据库初始化完成！")
        
    except Exception as e:
        session.rollback()
        print(f"初始化失败: {e}")
        raise
    finally:
        session.close()


if __name__ == '__main__':
    init_database()
