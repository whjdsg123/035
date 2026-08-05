from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, request, jsonify, g
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
import hashlib

from config import Config
from models import Base, User, CustomerProfile, WorkerProfile, Order, Review, ServiceCategory
from services.order_service import OrderService
from services.budget_service import BudgetService
from services.star_service import StarService
from services.equipment_service import EquipmentService
from services.notification_service import NotificationService

app = Flask(__name__)
app.config.from_object(Config)

db = SQLAlchemy(app)
jwt = JWTManager(app)

Base.metadata.create_all(db.engine)


def role_required(*roles):
    def decorator(f):
        @wraps(f)
        @jwt_required()
        def decorated_function(*args, **kwargs):
            current_user_id = get_jwt_identity()
            user = db.session.query(User).filter(User.id == current_user_id).first()
            if not user or user.role not in roles:
                return jsonify({'error': '权限不足'}), 403
            g.current_user = user
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def get_current_user():
    return getattr(g, 'current_user', None)


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


@app.route('/api/auth/register', methods=['POST'])
def register():
    data = request.get_json()
    
    username = data.get('username')
    password = data.get('password')
    name = data.get('name')
    phone = data.get('phone')
    email = data.get('email')
    role = data.get('role', 'customer')
    
    if not all([username, password, name]):
        return jsonify({'error': '缺少必要字段'}), 400
    
    if db.session.query(User).filter(User.username == username).first():
        return jsonify({'error': '用户名已存在'}), 400
    
    user = User(
        username=username,
        password_hash=hash_password(password),
        role=role,
        name=name,
        phone=phone,
        email=email
    )
    db.session.add(user)
    db.session.flush()
    
    if role == 'customer':
        customer_profile = CustomerProfile(user_id=user.id)
        db.session.add(customer_profile)
    elif role == 'worker':
        worker_type = data.get('worker_type', 'cleaner')
        worker_profile = WorkerProfile(
            user_id=user.id,
            worker_type=worker_type
        )
        db.session.add(worker_profile)
    
    db.session.commit()
    
    access_token = create_access_token(identity=user.id)
    return jsonify({
        'message': '注册成功',
        'access_token': access_token,
        'user': {
            'id': user.id,
            'username': user.username,
            'name': user.name,
            'role': user.role
        }
    }), 201


@app.route('/api/auth/login', methods=['POST'])
def login():
    data = request.get_json()
    
    username = data.get('username')
    password = data.get('password')
    
    if not all([username, password]):
        return jsonify({'error': '缺少必要字段'}), 400
    
    user = db.session.query(User).filter(User.username == username).first()
    
    if not user or user.password_hash != hash_password(password):
        return jsonify({'error': '用户名或密码错误'}), 401
    
    access_token = create_access_token(identity=user.id)
    return jsonify({
        'message': '登录成功',
        'access_token': access_token,
        'user': {
            'id': user.id,
            'username': user.username,
            'name': user.name,
            'role': user.role
        }
    })


@app.route('/api/auth/profile', methods=['GET'])
@jwt_required()
def get_profile():
    current_user_id = get_jwt_identity()
    user = db.session.query(User).filter(User.id == current_user_id).first()
    
    if not user:
        return jsonify({'error': '用户不存在'}), 404
    
    profile_data = {
        'id': user.id,
        'username': user.username,
        'name': user.name,
        'phone': user.phone,
        'email': user.email,
        'role': user.role
    }
    
    if user.role == 'customer' and user.customer_profile:
        profile_data['customer_profile'] = {
            'address': user.customer_profile.address,
            'balance': user.customer_profile.balance,
            'frozen_balance': user.customer_profile.frozen_balance,
            'total_spent': user.customer_profile.total_spent
        }
    
    if user.role == 'worker' and user.worker_profile:
        profile_data['worker_profile'] = {
            'worker_type': user.worker_profile.worker_type,
            'skill_level': user.worker_profile.skill_level,
            'star_rating': user.worker_profile.star_rating,
            'total_orders': user.worker_profile.total_orders,
            'completed_orders': user.worker_profile.completed_orders,
            'average_rating': user.worker_profile.average_rating
        }
    
    return jsonify(profile_data)


@app.route('/api/service-categories', methods=['GET'])
def get_service_categories():
    categories = db.session.query(ServiceCategory).filter(
        ServiceCategory.is_active == True
    ).all()
    
    return jsonify([{
        'id': c.id,
        'name': c.name,
        'description': c.description,
        'base_price': c.base_price,
        'unit': c.unit,
        'requires_skill': c.requires_skill,
        'min_skill_level': c.min_skill_level
    } for c in categories])


@app.route('/api/orders', methods=['POST'])
@jwt_required()
@role_required('customer')
def create_order():
    current_user = get_current_user()
    data = request.get_json()
    
    order_service = OrderService(db.session)
    budget_service = BudgetService(db.session)
    
    try:
        service_category_id = data.get('service_category_id')
        scheduled_start_time = datetime.fromisoformat(data.get('scheduled_start_time'))
        scheduled_end_time = datetime.fromisoformat(data.get('scheduled_end_time'))
        service_address = data.get('service_address')
        special_requirements = data.get('special_requirements')
        worker_id = data.get('worker_id')
        
        customer_profile = db.session.query(CustomerProfile).filter(
            CustomerProfile.user_id == current_user.id
        ).first()
        
        if not customer_profile:
            return jsonify({'error': '客户信息不存在'}), 400
        
        order = order_service.create_order(
            customer_id=customer_profile.id,
            service_category_id=service_category_id,
            scheduled_start_time=scheduled_start_time,
            scheduled_end_time=scheduled_end_time,
            service_address=service_address,
            special_requirements=special_requirements,
            worker_id=worker_id
        )
        
        can_assign, message = budget_service.check_worker_assignable(order.id)
        if not can_assign and not worker_id:
            order_service.freeze_amount(order.id)
        
        db.session.commit()
        
        return jsonify({
            'message': '订单创建成功',
            'order': {
                'id': order.id,
                'order_number': order.order_number,
                'status': order.status,
                'total_amount': order.total_amount,
                'scheduled_start_time': order.scheduled_start_time.isoformat(),
                'scheduled_end_time': order.scheduled_end_time.isoformat()
            }
        }), 201
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@app.route('/api/orders/<int:order_id>/confirm', methods=['POST'])
@jwt_required()
@role_required('customer', 'manager', 'admin')
def confirm_order(order_id):
    order_service = OrderService(db.session)
    budget_service = BudgetService(db.session)
    
    try:
        order = order_service.confirm_order(order_id)
        
        can_assign, message = budget_service.check_worker_assignable(order_id)
        if not can_assign:
            budget_service.freeze_amount(order_id)
        
        notification_service = NotificationService(db.session)
        notification_service.send_order_status_notification(order_id, 'confirmed')
        
        db.session.commit()
        
        return jsonify({
            'message': '订单确认成功',
            'order': {
                'id': order.id,
                'status': order.status
            }
        })
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/orders/<int:order_id>/assign', methods=['POST'])
@jwt_required()
@role_required('manager', 'admin')
def assign_worker(order_id):
    data = request.get_json()
    worker_id = data.get('worker_id')
    
    if not worker_id:
        return jsonify({'error': '请选择家政员'}), 400
    
    order_service = OrderService(db.session)
    budget_service = BudgetService(db.session)
    
    try:
        can_assign, message = budget_service.check_worker_assignable(order_id)
        if not can_assign:
            return jsonify({'error': message}), 400
        
        order = order_service.assign_worker(order_id, worker_id)
        
        notification_service = NotificationService(db.session)
        notification_service.send_order_status_notification(order_id, 'assigned')
        
        db.session.commit()
        
        return jsonify({
            'message': '派单成功',
            'order': {
                'id': order.id,
                'status': order.status,
                'worker_id': order.worker_id
            }
        })
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/orders/<int:order_id>/start', methods=['POST'])
@jwt_required()
@role_required('worker', 'manager', 'admin')
def start_service(order_id):
    order_service = OrderService(db.session)
    
    try:
        order = order_service.start_service(order_id)
        db.session.commit()
        
        return jsonify({
            'message': '服务开始',
            'order': {
                'id': order.id,
                'status': order.status,
                'actual_start_time': order.actual_start_time.isoformat() if order.actual_start_time else None
            }
        })
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/orders/<int:order_id>/complete', methods=['POST'])
@jwt_required()
@role_required('worker', 'manager', 'admin')
def complete_service(order_id):
    data = request.get_json()
    additional_charges = data.get('additional_charges', 0.0)
    discount_amount = data.get('discount_amount', 0.0)
    
    order_service = OrderService(db.session)
    budget_service = BudgetService(db.session)
    notification_service = NotificationService(db.session)
    
    try:
        order = order_service.complete_service(
            order_id,
            additional_charges=additional_charges,
            discount_amount=discount_amount
        )
        
        budget_service.charge_for_order(order_id)
        
        notification_service.send_order_status_notification(order_id, 'completed')
        notification_service.create_service_report_todo(order_id)
        
        db.session.commit()
        
        return jsonify({
            'message': '服务完成',
            'order': {
                'id': order.id,
                'status': order.status,
                'actual_end_time': order.actual_end_time.isoformat() if order.actual_end_time else None,
                'total_amount': order.total_amount,
                'actual_paid': order.actual_paid
            }
        })
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/orders/<int:order_id>/cancel', methods=['POST'])
@jwt_required()
def cancel_order(order_id):
    current_user_id = get_jwt_identity()
    user = db.session.query(User).filter(User.id == current_user_id).first()
    
    data = request.get_json()
    cancellation_reason = data.get('cancellation_reason', '用户取消')
    
    order_service = OrderService(db.session)
    budget_service = BudgetService(db.session)
    notification_service = NotificationService(db.session)
    
    try:
        order = order_service.cancel_order(
            order_id,
            cancellation_reason=cancellation_reason,
            cancelled_by=user.role
        )
        
        if order.frozen_amount > 0:
            budget_service.unfreeze_amount(order_id, '订单取消')
        
        notification_service.send_order_status_notification(order_id, 'cancelled')
        
        db.session.commit()
        
        return jsonify({
            'message': '订单已取消',
            'order': {
                'id': order.id,
                'status': order.status,
                'cancellation_reason': order.cancellation_reason
            }
        })
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/orders/<int:order_id>/review', methods=['POST'])
@jwt_required()
@role_required('customer')
def create_review(order_id):
    current_user = get_current_user()
    data = request.get_json()
    
    rating = data.get('rating')
    comment = data.get('comment')
    
    if not rating or rating < 1 or rating > 5:
        return jsonify({'error': '评分必须在1-5之间'}), 400
    
    order_service = OrderService(db.session)
    star_service = StarService(db.session)
    
    try:
        customer_profile = db.session.query(CustomerProfile).filter(
            CustomerProfile.user_id == current_user.id
        ).first()
        
        order = order_service.get_order_by_id(order_id)
        if not order:
            return jsonify({'error': '订单不存在'}), 404
        
        review = order_service.create_review(
            order_id=order_id,
            customer_id=customer_profile.id,
            worker_id=order.worker_id,
            rating=rating,
            comment=comment
        )
        
        star_service.verify_review(review.id)
        
        db.session.commit()
        
        return jsonify({
            'message': '评价提交成功',
            'review': {
                'id': review.id,
                'rating': review.rating,
                'comment': review.comment,
                'is_verified': review.is_verified,
                'is_duplicate': review.is_duplicate
            }
        }), 201
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/orders/<int:order_id>', methods=['GET'])
@jwt_required()
def get_order(order_id):
    order_service = OrderService(db.session)
    order = order_service.get_order_by_id(order_id)
    
    if not order:
        return jsonify({'error': '订单不存在'}), 404
    
    return jsonify({
        'id': order.id,
        'order_number': order.order_number,
        'status': order.status,
        'service_address': order.service_address,
        'scheduled_start_time': order.scheduled_start_time.isoformat(),
        'scheduled_end_time': order.scheduled_end_time.isoformat(),
        'actual_start_time': order.actual_start_time.isoformat() if order.actual_start_time else None,
        'actual_end_time': order.actual_end_time.isoformat() if order.actual_end_time else None,
        'base_price': order.base_price,
        'additional_charges': order.additional_charges,
        'discount_amount': order.discount_amount,
        'total_amount': order.total_amount,
        'frozen_amount': order.frozen_amount,
        'actual_paid': order.actual_paid,
        'special_requirements': order.special_requirements,
        'worker_id': order.worker_id,
        'customer_id': order.customer_id
    })


@app.route('/api/orders', methods=['GET'])
@jwt_required()
def get_orders():
    current_user_id = get_jwt_identity()
    user = db.session.query(User).filter(User.id == current_user_id).first()
    
    order_service = OrderService(db.session)
    status = request.args.get('status')
    limit = int(request.args.get('limit', 20))
    offset = int(request.args.get('offset', 0))
    
    orders = []
    if user.role == 'customer':
        customer_profile = db.session.query(CustomerProfile).filter(
            CustomerProfile.user_id == user.id
        ).first()
        if customer_profile:
            orders = order_service.get_customer_orders(
                customer_profile.id, status=status, limit=limit, offset=offset
            )
    elif user.role == 'worker':
        worker_profile = db.session.query(WorkerProfile).filter(
            WorkerProfile.user_id == user.id
        ).first()
        if worker_profile:
            orders = order_service.get_worker_orders(
                worker_profile.id, status=status, limit=limit, offset=offset
            )
    else:
        query = db.session.query(Order)
        if status:
            query = query.filter(Order.status == status)
        orders = query.order_by(Order.created_at.desc()).offset(offset).limit(limit).all()
    
    return jsonify([{
        'id': o.id,
        'order_number': o.order_number,
        'status': o.status,
        'total_amount': o.total_amount,
        'scheduled_start_time': o.scheduled_start_time.isoformat(),
        'worker_id': o.worker_id
    } for o in orders])


@app.route('/api/workers/available', methods=['GET'])
@jwt_required()
def get_available_workers():
    order_service = OrderService(db.session)
    
    service_category_id = request.args.get('service_category_id', type=int)
    scheduled_start_time_str = request.args.get('scheduled_start_time')
    scheduled_end_time_str = request.args.get('scheduled_end_time')
    
    if not all([service_category_id, scheduled_start_time_str, scheduled_end_time_str]):
        return jsonify({'error': '缺少必要参数'}), 400
    
    try:
        scheduled_start_time = datetime.fromisoformat(scheduled_start_time_str)
        scheduled_end_time = datetime.fromisoformat(scheduled_end_time_str)
    except ValueError:
        return jsonify({'error': '时间格式错误'}), 400
    
    workers = order_service.search_available_workers(
        service_category_id, scheduled_start_time, scheduled_end_time
    )
    
    return jsonify([{
        'id': w.id,
        'worker_type': w.worker_type,
        'skill_level': w.skill_level,
        'star_rating': w.star_rating,
        'average_rating': w.average_rating,
        'completed_orders': w.completed_orders,
        'name': w.user.name if w.user else None
    } for w in workers])


@app.route('/api/balance/recharge', methods=['POST'])
@jwt_required()
@role_required('customer')
def recharge_balance():
    current_user = get_current_user()
    data = request.get_json()
    
    amount = data.get('amount')
    description = data.get('description', '账户充值')
    
    if not amount or amount <= 0:
        return jsonify({'error': '充值金额必须大于0'}), 400
    
    budget_service = BudgetService(db.session)
    
    try:
        customer_profile = db.session.query(CustomerProfile).filter(
            CustomerProfile.user_id == current_user.id
        ).first()
        
        if not customer_profile:
            return jsonify({'error': '客户信息不存在'}), 400
        
        transaction = budget_service.recharge_balance(
            customer_profile.id, amount, description
        )
        
        db.session.commit()
        
        return jsonify({
            'message': '充值成功',
            'transaction': {
                'id': transaction.id,
                'transaction_number': transaction.transaction_number,
                'amount': transaction.amount,
                'balance_after': transaction.balance_after,
                'created_at': transaction.created_at.isoformat()
            }
        }), 201
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/balance', methods=['GET'])
@jwt_required()
@role_required('customer')
def get_balance():
    current_user = get_current_user()
    budget_service = BudgetService(db.session)
    
    try:
        customer_profile = db.session.query(CustomerProfile).filter(
            CustomerProfile.user_id == current_user.id
        ).first()
        
        if not customer_profile:
            return jsonify({'error': '客户信息不存在'}), 400
        
        balance_info = budget_service.get_customer_balance(customer_profile.id)
        return jsonify(balance_info)
        
    except ValueError as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/transactions', methods=['GET'])
@jwt_required()
@role_required('customer')
def get_transactions():
    current_user = get_current_user()
    budget_service = BudgetService(db.session)
    
    transaction_type = request.args.get('type')
    limit = int(request.args.get('limit', 50))
    offset = int(request.args.get('offset', 0))
    
    customer_profile = db.session.query(CustomerProfile).filter(
        CustomerProfile.user_id == current_user.id
    ).first()
    
    if not customer_profile:
        return jsonify({'error': '客户信息不存在'}), 400
    
    transactions = budget_service.get_transaction_history(
        customer_profile.id, transaction_type=transaction_type, limit=limit, offset=offset
    )
    
    return jsonify([{
        'id': t.id,
        'transaction_number': t.transaction_number,
        'transaction_type': t.transaction_type,
        'amount': t.amount,
        'balance_before': t.balance_before,
        'balance_after': t.balance_after,
        'description': t.description,
        'created_at': t.created_at.isoformat()
    } for t in transactions])


@app.route('/api/stars/eligibility', methods=['GET'])
@jwt_required()
@role_required('worker')
def check_star_eligibility():
    current_user = get_current_user()
    star_service = StarService(db.session)
    
    worker_profile = db.session.query(WorkerProfile).filter(
        WorkerProfile.user_id == current_user.id
    ).first()
    
    if not worker_profile:
        return jsonify({'error': '家政员信息不存在'}), 400
    
    eligibility = star_service.check_star_eligibility(worker_profile.id)
    return jsonify(eligibility)


@app.route('/api/stars/apply', methods=['POST'])
@jwt_required()
@role_required('worker')
def apply_star_upgrade():
    current_user = get_current_user()
    star_service = StarService(db.session)
    
    worker_profile = db.session.query(WorkerProfile).filter(
        WorkerProfile.user_id == current_user.id
    ).first()
    
    if not worker_profile:
        return jsonify({'error': '家政员信息不存在'}), 400
    
    try:
        application = star_service.submit_star_application(worker_profile.id)
        db.session.commit()
        
        return jsonify({
            'message': '升星申请已提交',
            'application': {
                'id': application.id,
                'current_star': application.current_star,
                'requested_star': application.requested_star,
                'status': application.status,
                'submitted_at': application.submitted_at.isoformat()
            }
        }), 201
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/stars/applications', methods=['GET'])
@jwt_required()
@role_required('manager', 'admin')
def get_pending_applications():
    star_service = StarService(db.session)
    
    limit = int(request.args.get('limit', 50))
    offset = int(request.args.get('offset', 0))
    
    applications = star_service.get_pending_applications(limit=limit, offset=offset)
    
    return jsonify([{
        'id': a.id,
        'worker_id': a.worker_id,
        'current_star': a.current_star,
        'requested_star': a.requested_star,
        'review_count': a.review_count,
        'average_rating': a.average_rating,
        'status': a.status,
        'submitted_at': a.submitted_at.isoformat()
    } for a in applications])


@app.route('/api/stars/applications/<int:application_id>/review', methods=['POST'])
@jwt_required()
@role_required('manager', 'admin')
def review_application(application_id):
    current_user = get_current_user()
    data = request.get_json()
    
    approve = data.get('approve', False)
    review_notes = data.get('review_notes')
    
    star_service = StarService(db.session)
    
    try:
        application = star_service.review_star_application(
            application_id, current_user.id, approve, review_notes
        )
        db.session.commit()
        
        return jsonify({
            'message': '审核完成',
            'application': {
                'id': application.id,
                'status': application.status,
                'reviewed_at': application.reviewed_at.isoformat() if application.reviewed_at else None
            }
        })
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/equipment', methods=['GET'])
@jwt_required()
def get_equipment():
    equipment_service = EquipmentService(db.session)
    
    equipment_type = request.args.get('type')
    min_skill_level = request.args.get('min_skill_level', type=int)
    
    equipment_list = equipment_service.get_available_equipment(
        equipment_type=equipment_type,
        min_skill_level=min_skill_level
    )
    
    return jsonify([{
        'id': e.id,
        'name': e.name,
        'equipment_type': e.equipment_type,
        'serial_number': e.serial_number,
        'status': e.status,
        'min_skill_level': e.min_skill_level,
        'location': e.location,
        'total_usage_hours': e.total_usage_hours
    } for e in equipment_list])


@app.route('/api/equipment/<int:equipment_id>/status', methods=['GET'])
@jwt_required()
def get_equipment_status(equipment_id):
    equipment_service = EquipmentService(db.session)
    
    try:
        status = equipment_service.get_equipment_status(equipment_id)
        return jsonify(status)
    except ValueError as e:
        return jsonify({'error': str(e)}), 404


@app.route('/api/equipment/reserve', methods=['POST'])
@jwt_required()
@role_required('worker')
def reserve_equipment():
    current_user = get_current_user()
    data = request.get_json()
    
    equipment_id = data.get('equipment_id')
    order_id = data.get('order_id')
    reserved_start_time_str = data.get('reserved_start_time')
    reserved_end_time_str = data.get('reserved_end_time')
    
    if not all([equipment_id, order_id, reserved_start_time_str, reserved_end_time_str]):
        return jsonify({'error': '缺少必要参数'}), 400
    
    try:
        reserved_start_time = datetime.fromisoformat(reserved_start_time_str)
        reserved_end_time = datetime.fromisoformat(reserved_end_time_str)
    except ValueError:
        return jsonify({'error': '时间格式错误'}), 400
    
    equipment_service = EquipmentService(db.session)
    
    try:
        worker_profile = db.session.query(WorkerProfile).filter(
            WorkerProfile.user_id == current_user.id
        ).first()
        
        if not worker_profile:
            return jsonify({'error': '家政员信息不存在'}), 400
        
        reservation = equipment_service.reserve_equipment(
            equipment_id=equipment_id,
            order_id=order_id,
            worker_id=worker_profile.id,
            reserved_start_time=reserved_start_time,
            reserved_end_time=reserved_end_time
        )
        
        db.session.commit()
        
        return jsonify({
            'message': '设备预约成功',
            'reservation': {
                'id': reservation.id,
                'equipment_id': reservation.equipment_id,
                'order_id': reservation.order_id,
                'status': reservation.status,
                'reserved_start_time': reservation.reserved_start_time.isoformat(),
                'reserved_end_time': reservation.reserved_end_time.isoformat()
            }
        }), 201
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/equipment/scan', methods=['POST'])
@jwt_required()
@role_required('worker')
def scan_equipment():
    current_user = get_current_user()
    data = request.get_json()
    
    qr_code = data.get('qr_code')
    
    if not qr_code:
        return jsonify({'error': '缺少二维码信息'}), 400
    
    equipment_service = EquipmentService(db.session)
    
    try:
        worker_profile = db.session.query(WorkerProfile).filter(
            WorkerProfile.user_id == current_user.id
        ).first()
        
        if not worker_profile:
            return jsonify({'error': '家政员信息不存在'}), 400
        
        reservation, usage = equipment_service.scan_qr_and_start(qr_code, worker_profile.id)
        db.session.commit()
        
        return jsonify({
            'message': '设备已开机',
            'reservation': {
                'id': reservation.id,
                'status': reservation.status,
                'qr_scanned_at': reservation.qr_scanned_at.isoformat()
            },
            'usage': {
                'id': usage.id,
                'start_time': usage.start_time.isoformat()
            }
        })
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/equipment/reservations/<int:reservation_id>/finish', methods=['POST'])
@jwt_required()
@role_required('worker')
def finish_equipment_usage(reservation_id):
    data = request.get_json()
    
    consumables_used = data.get('consumables_used')
    notes = data.get('notes')
    
    equipment_service = EquipmentService(db.session)
    
    try:
        usage = equipment_service.finish_equipment_usage(
            reservation_id, consumables_used, notes
        )
        db.session.commit()
        
        return jsonify({
            'message': '设备使用已结束',
            'usage': {
                'id': usage.id,
                'end_time': usage.end_time.isoformat() if usage.end_time else None,
                'duration_minutes': usage.duration_minutes,
                'consumables_used': usage.consumables_used
            }
        })
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/messages', methods=['GET'])
@jwt_required()
def get_messages():
    current_user_id = get_jwt_identity()
    notification_service = NotificationService(db.session)
    
    is_read = request.args.get('is_read', type=lambda x: x.lower() == 'true')
    message_type = request.args.get('type')
    limit = int(request.args.get('limit', 50))
    offset = int(request.args.get('offset', 0))
    
    messages = notification_service.get_user_messages(
        current_user_id, is_read=is_read, message_type=message_type, limit=limit, offset=offset
    )
    
    return jsonify([{
        'id': m.id,
        'message_type': m.message_type,
        'title': m.title,
        'content': m.content,
        'is_read': m.is_read,
        'read_at': m.read_at.isoformat() if m.read_at else None,
        'related_order_id': m.related_order_id,
        'related_type': m.related_type,
        'created_at': m.created_at.isoformat()
    } for m in messages])


@app.route('/api/messages/<int:message_id>/read', methods=['POST'])
@jwt_required()
def mark_message_read(message_id):
    notification_service = NotificationService(db.session)
    
    try:
        message = notification_service.mark_message_read(message_id)
        db.session.commit()
        
        return jsonify({
            'message': '已标记为已读',
            'message_id': message.id,
            'is_read': message.is_read
        })
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/messages/unread-count', methods=['GET'])
@jwt_required()
def get_unread_count():
    current_user_id = get_jwt_identity()
    notification_service = NotificationService(db.session)
    
    count = notification_service.get_unread_message_count(current_user_id)
    return jsonify({'unread_count': count})


@app.route('/api/todos', methods=['GET'])
@jwt_required()
def get_todos():
    current_user_id = get_jwt_identity()
    notification_service = NotificationService(db.session)
    
    status = request.args.get('status')
    assignee_id = request.args.get('assignee_id', type=int)
    limit = int(request.args.get('limit', 50))
    offset = int(request.args.get('offset', 0))
    
    todos = notification_service.get_user_todos(
        current_user_id, status=status, assignee_id=assignee_id, limit=limit, offset=offset
    )
    
    return jsonify([{
        'id': t.id,
        'title': t.title,
        'description': t.description,
        'priority': t.priority,
        'status': t.status,
        'related_order_id': t.related_order_id,
        'related_type': t.related_type,
        'due_date': t.due_date.isoformat() if t.due_date else None,
        'completed_at': t.completed_at.isoformat() if t.completed_at else None,
        'created_at': t.created_at.isoformat()
    } for t in todos])


@app.route('/api/todos/<int:todo_id>/complete', methods=['POST'])
@jwt_required()
def complete_todo(todo_id):
    notification_service = NotificationService(db.session)
    
    try:
        todo = notification_service.mark_todo_completed(todo_id)
        db.session.commit()
        
        return jsonify({
            'message': '待办已完成',
            'todo_id': todo.id,
            'status': todo.status,
            'completed_at': todo.completed_at.isoformat() if todo.completed_at else None
        })
        
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/todos/pending-count', methods=['GET'])
@jwt_required()
def get_pending_todo_count():
    current_user_id = get_jwt_identity()
    notification_service = NotificationService(db.session)
    
    count = notification_service.get_pending_todo_count(current_user_id)
    return jsonify({'pending_count': count})


@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': '资源不存在'}), 404


@app.errorhandler(500)
def internal_error(error):
    db.session.rollback()
    return jsonify({'error': '服务器内部错误'}), 500


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
