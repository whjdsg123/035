from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from typing import Optional, List, Dict, Any
from sqlalchemy.exc import IntegrityError
import uuid
import hashlib

from models import Order, CustomerProfile, Transaction, ServiceCategory, BalanceLock, RefundRequest
from config import Config


class BudgetService:
    def __init__(self, db_session: Session):
        self.db = db_session
    
    def generate_transaction_number(self) -> str:
        date_str = datetime.now().strftime('%Y%m%d')
        random_str = uuid.uuid4().hex[:6].upper()
        return f"TX{date_str}{random_str}"
    
    def recharge_balance(self, customer_id: int, amount: float, 
                          description: Optional[str] = None) -> Transaction:
        if amount <= 0:
            raise ValueError("充值金额必须大于0")
        
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        balance_before = customer.balance
        customer.balance += amount
        balance_after = customer.balance
        
        transaction = Transaction(
            transaction_number=self.generate_transaction_number(),
            customer_id=customer_id,
            transaction_type='deposit',
            amount=amount,
            balance_before=balance_before,
            balance_after=balance_after,
            description=description or '账户充值'
        )
        
        self.db.add(transaction)
        self.db.flush()
        
        return transaction
    
    def freeze_amount(self, order_id: int) -> Transaction:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == order.customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        available_balance = customer.balance - customer.frozen_balance
        if available_balance < order.total_amount:
            raise ValueError(f"账户余额不足，需要{order.total_amount}元，当前可用余额{available_balance}元")
        
        balance_before = customer.frozen_balance
        customer.frozen_balance += order.total_amount
        balance_after = customer.frozen_balance
        
        order.frozen_amount = order.total_amount
        
        transaction = Transaction(
            transaction_number=self.generate_transaction_number(),
            customer_id=order.customer_id,
            order_id=order_id,
            transaction_type='freeze',
            amount=order.total_amount,
            balance_before=balance_before,
            balance_after=balance_after,
            description=f"订单{order.order_number}冻结金额"
        )
        
        self.db.add(transaction)
        self.db.flush()
        
        return transaction
    
    def unfreeze_amount(self, order_id: int, reason: Optional[str] = None) -> Transaction:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.frozen_amount <= 0:
            raise ValueError("该订单没有冻结金额")
        
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == order.customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        balance_before = customer.frozen_balance
        customer.frozen_balance -= order.frozen_amount
        balance_after = customer.frozen_balance
        
        transaction = Transaction(
            transaction_number=self.generate_transaction_number(),
            customer_id=order.customer_id,
            order_id=order_id,
            transaction_type='unfreeze',
            amount=order.frozen_amount,
            balance_before=balance_before,
            balance_after=balance_after,
            description=reason or f"订单{order.order_number}解冻金额"
        )
        
        order.frozen_amount = 0
        
        self.db.add(transaction)
        self.db.flush()
        
        return transaction
    
    def charge_for_order(self, order_id: int, actual_amount: Optional[float] = None) -> List[Transaction]:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.status != 'completed':
            raise ValueError(f"订单状态为{order.status}，无法扣费")
        
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == order.customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        charge_amount = actual_amount if actual_amount is not None else order.total_amount
        if charge_amount <= 0:
            raise ValueError("扣费金额必须大于0")
        
        transactions = []
        
        if order.frozen_amount > 0:
            if order.frozen_amount >= charge_amount:
                frozen_before = customer.frozen_balance
                customer.frozen_balance -= charge_amount
                frozen_after = customer.frozen_balance
                
                balance_before = customer.balance
                customer.balance -= charge_amount
                balance_after = customer.balance
                
                customer.total_spent += charge_amount
                
                transaction = Transaction(
                    transaction_number=self.generate_transaction_number(),
                    customer_id=order.customer_id,
                    order_id=order_id,
                    transaction_type='charge',
                    amount=charge_amount,
                    balance_before=balance_before,
                    balance_after=balance_after,
                    description=f"订单{order.order_number}扣费（从冻结金额扣除）"
                )
                self.db.add(transaction)
                transactions.append(transaction)
                
                order.actual_paid = charge_amount
                
                if order.frozen_amount > charge_amount:
                    unfreeze_amount = order.frozen_amount - charge_amount
                    frozen_before_uf = customer.frozen_balance
                    customer.frozen_balance -= unfreeze_amount
                    frozen_after_uf = customer.frozen_balance
                    
                    unfreeze_trans = Transaction(
                        transaction_number=self.generate_transaction_number(),
                        customer_id=order.customer_id,
                        order_id=order_id,
                        transaction_type='unfreeze',
                        amount=unfreeze_amount,
                        balance_before=frozen_before_uf,
                        balance_after=frozen_after_uf,
                        description=f"订单{order.order_number}超额冻结金额解冻"
                    )
                    self.db.add(unfreeze_trans)
                    transactions.append(unfreeze_trans)
                
                order.frozen_amount = 0
            else:
                frozen_before = customer.frozen_balance
                customer.frozen_balance -= order.frozen_amount
                frozen_after = customer.frozen_balance
                
                balance_before = customer.balance
                customer.balance -= order.frozen_amount
                balance_after = customer.balance
                
                transaction1 = Transaction(
                    transaction_number=self.generate_transaction_number(),
                    customer_id=order.customer_id,
                    order_id=order_id,
                    transaction_type='charge',
                    amount=order.frozen_amount,
                    balance_before=balance_before,
                    balance_after=balance_after,
                    description=f"订单{order.order_number}扣费（冻结金额部分）"
                )
                self.db.add(transaction1)
                transactions.append(transaction1)
                
                remaining_amount = charge_amount - order.frozen_amount
                available_balance = customer.balance - customer.frozen_balance
                
                if available_balance < remaining_amount:
                    raise ValueError(f"账户余额不足，还需{remaining_amount}元，当前可用余额{available_balance}元")
                
                balance_before2 = customer.balance
                customer.balance -= remaining_amount
                balance_after2 = customer.balance
                
                transaction2 = Transaction(
                    transaction_number=self.generate_transaction_number(),
                    customer_id=order.customer_id,
                    order_id=order_id,
                    transaction_type='charge',
                    amount=remaining_amount,
                    balance_before=balance_before2,
                    balance_after=balance_after2,
                    description=f"订单{order.order_number}扣费（余额部分）"
                )
                self.db.add(transaction2)
                transactions.append(transaction2)
                
                customer.total_spent += charge_amount
                order.actual_paid = charge_amount
                order.frozen_amount = 0
        else:
            available_balance = customer.balance - customer.frozen_balance
            if available_balance < charge_amount:
                raise ValueError(f"账户余额不足，需要{charge_amount}元，当前可用余额{available_balance}元")
            
            balance_before = customer.balance
            customer.balance -= charge_amount
            balance_after = customer.balance
            
            customer.total_spent += charge_amount
            
            transaction = Transaction(
                transaction_number=self.generate_transaction_number(),
                customer_id=order.customer_id,
                order_id=order_id,
                transaction_type='charge',
                amount=charge_amount,
                balance_before=balance_before,
                balance_after=balance_after,
                description=f"订单{order.order_number}扣费"
            )
            self.db.add(transaction)
            transactions.append(transaction)
            
            order.actual_paid = charge_amount
        
        self.db.flush()
        return transactions
    
    def refund_order(self, order_id: int, refund_amount: float, 
                      reason: Optional[str] = None) -> Transaction:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.actual_paid < refund_amount:
            raise ValueError(f"退款金额不能大于已支付金额，已支付{order.actual_paid}元")
        
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == order.customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        balance_before = customer.balance
        customer.balance += refund_amount
        balance_after = customer.balance
        
        transaction = Transaction(
            transaction_number=self.generate_transaction_number(),
            customer_id=order.customer_id,
            order_id=order_id,
            transaction_type='refund',
            amount=refund_amount,
            balance_before=balance_before,
            balance_after=balance_after,
            description=reason or f"订单{order.order_number}退款"
        )
        
        self.db.add(transaction)
        self.db.flush()
        
        return transaction
    
    def check_affordability(self, customer_id: int, amount: float) -> tuple:
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        available_balance = customer.balance - customer.frozen_balance
        can_afford = available_balance >= amount
        
        return can_afford, available_balance
    
    def check_worker_assignable(self, order_id: int) -> tuple:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == order.customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        if customer.is_blacklisted:
            return False, "客户已被拉黑，禁止派单"
        
        if order.frozen_amount >= order.total_amount:
            return True, "可以派单"
        
        available_balance = customer.balance - customer.frozen_balance
        if available_balance >= order.total_amount:
            return True, f"可以派单（可用余额{available_balance}元，订单金额{order.total_amount}元）"
        else:
            return False, f"账户余额不足，无法派单。需要{order.total_amount}元，当前可用余额{available_balance}元"
    
    def get_customer_balance(self, customer_id: int) -> dict:
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        available_balance = customer.balance - customer.frozen_balance
        
        return {
            'customer_id': customer_id,
            'total_balance': customer.balance,
            'frozen_balance': customer.frozen_balance,
            'available_balance': available_balance,
            'total_spent': customer.total_spent,
            'is_blacklisted': customer.is_blacklisted
        }
    
    def get_transaction_history(self, customer_id: int, transaction_type: Optional[str] = None,
                                  limit: int = 50, offset: int = 0) -> List[Transaction]:
        query = self.db.query(Transaction).filter(
            Transaction.customer_id == customer_id
        )
        if transaction_type:
            query = query.filter(Transaction.transaction_type == transaction_type)
        return query.order_by(Transaction.created_at.desc()).offset(offset).limit(limit).all()
    
    def blacklist_customer(self, customer_id: int, reason: Optional[str] = None) -> CustomerProfile:
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        customer.is_blacklisted = True
        self.db.flush()
        
        return customer
    
    def unblacklist_customer(self, customer_id: int) -> CustomerProfile:
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        customer.is_blacklisted = False
        self.db.flush()
        
        return customer
    
    def generate_lock_token(self, order_id: int, amount: float) -> str:
        token_data = f"{order_id}:{amount}:{datetime.utcnow().isoformat()}:{uuid.uuid4().hex}"
        return hashlib.sha256(token_data.encode()).hexdigest()
    
    def acquire_balance_lock(self, order_id: int, amount: Optional[float] = None) -> BalanceLock:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        existing_lock = self.db.query(BalanceLock).filter(
            BalanceLock.order_id == order_id,
            BalanceLock.status == 'active'
        ).first()
        if existing_lock:
            raise ValueError("该订单已有活跃的冻结锁")
        
        lock_amount = amount if amount is not None else order.total_amount
        
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == order.customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        available_balance = customer.balance - customer.frozen_balance
        if available_balance < lock_amount:
            raise ValueError(f"账户余额不足，需要{lock_amount}元，当前可用余额{available_balance}元")
        
        expires_at = datetime.utcnow() + timedelta(hours=Config.BALANCE_LOCK_EXPIRE_HOURS)
        
        lock_token = self.generate_lock_token(order_id, lock_amount)
        
        lock = BalanceLock(
            customer_id=order.customer_id,
            order_id=order_id,
            lock_token=lock_token,
            amount=lock_amount,
            status='active',
            expires_at=expires_at
        )
        
        try:
            self.db.add(lock)
            self.db.flush()
        except IntegrityError:
            self.db.rollback()
            raise ValueError("获取冻结锁失败，可能存在并发冲突")
        
        return lock
    
    def verify_balance_lock(self, order_id: int, lock_token: str) -> tuple:
        lock = self.db.query(BalanceLock).filter(
            BalanceLock.order_id == order_id,
            BalanceLock.lock_token == lock_token
        ).first()
        
        if not lock:
            return False, "锁不存在"
        
        if lock.status != 'active':
            return False, f"锁状态为{lock.status}，无法使用"
        
        if lock.expires_at < datetime.utcnow():
            lock.status = 'expired'
            self.db.flush()
            return False, "锁已过期"
        
        return True, "锁有效"
    
    def release_balance_lock(self, order_id: int, lock_token: Optional[str] = None) -> BalanceLock:
        query = self.db.query(BalanceLock).filter(
            BalanceLock.order_id == order_id,
            BalanceLock.status == 'active'
        )
        
        if lock_token:
            query = query.filter(BalanceLock.lock_token == lock_token)
        
        lock = query.first()
        
        if not lock:
            raise ValueError("未找到活跃的冻结锁")
        
        lock.status = 'released'
        lock.released_at = datetime.utcnow()
        
        self.db.flush()
        return lock
    
    def get_active_locks(self, customer_id: int) -> List[BalanceLock]:
        return self.db.query(BalanceLock).filter(
            BalanceLock.customer_id == customer_id,
            BalanceLock.status == 'active'
        ).all()
    
    def check_price_adjustment_affordability(self, order_id: int, 
                                                price_difference: float) -> tuple:
        if price_difference <= 0:
            return True, "价格调整为减少或不变，无需检查余额"
        
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        customer = self.db.query(CustomerProfile).filter(
            CustomerProfile.id == order.customer_id
        ).first()
        if not customer:
            raise ValueError("无效的客户")
        
        additional_needed = price_difference
        
        active_locks = self.db.query(BalanceLock).filter(
            BalanceLock.order_id == order_id,
            BalanceLock.status == 'active'
        ).all()
        
        locked_amount = sum(lock.amount for lock in active_locks)
        
        available_balance = customer.balance - customer.frozen_balance + locked_amount
        
        if available_balance >= additional_needed:
            return True, f"余额充足，需要追加{additional_needed}元，可用余额{available_balance}元"
        else:
            return False, f"余额不足，需要追加{additional_needed}元，当前可用余额{available_balance}元"
    
    def create_refund_request(self, order_id: int, customer_id: int,
                                refund_amount: float, refund_reason: str,
                                evidence_urls: Optional[List[str]] = None) -> RefundRequest:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if order.customer_id != customer_id:
            raise ValueError("只能申请自己订单的退款")
        
        if order.status not in ['completed', 'reviewed', 'cancelled']:
            raise ValueError(f"订单状态为{order.status}，无法申请退款")
        
        days_since_completion = None
        if order.actual_end_time:
            days_since_completion = (datetime.utcnow() - order.actual_end_time).days
        elif order.cancelled_at:
            days_since_completion = (datetime.utcnow() - order.cancelled_at).days
        
        if days_since_completion is not None and days_since_completion > Config.REFUND_REQUEST_DAYS_LIMIT:
            raise ValueError(f"退款申请已超过期限，订单完成超过{Config.REFUND_REQUEST_DAYS_LIMIT}天")
        
        if refund_amount <= 0:
            raise ValueError("退款金额必须大于0")
        
        max_refundable = order.actual_paid
        if refund_amount > max_refundable:
            raise ValueError(f"退款金额不能大于已支付金额，最大可退{max_refundable}元")
        
        existing_request = self.db.query(RefundRequest).filter(
            RefundRequest.order_id == order_id,
            RefundRequest.status.in_(['pending', 'processing', 'approved'])
        ).first()
        if existing_request:
            raise ValueError("该订单已有待处理的退款申请")
        
        request = RefundRequest(
            order_id=order_id,
            customer_id=customer_id,
            refund_amount=refund_amount,
            refund_reason=refund_reason,
            evidence_urls=','.join(evidence_urls) if evidence_urls else None,
            status='pending'
        )
        
        self.db.add(request)
        self.db.flush()
        
        return request
    
    def review_refund_request(self, request_id: int, reviewer_id: int,
                                approve: bool, review_notes: Optional[str] = None) -> RefundRequest:
        request = self.db.query(RefundRequest).filter(
            RefundRequest.id == request_id
        ).first()
        
        if not request:
            raise ValueError("退款申请不存在")
        
        if request.status != 'pending':
            raise ValueError(f"退款申请状态为{request.status}，无法审核")
        
        request.reviewer_id = reviewer_id
        request.review_notes = review_notes
        request.reviewed_at = datetime.utcnow()
        
        if approve:
            request.status = 'approved'
            
            order = self.db.query(Order).filter(Order.id == request.order_id).first()
            if order:
                transaction = self.refund_order(
                    request.order_id,
                    request.refund_amount,
                    f"退款申请审核通过: {review_notes or ''}"
                )
                request.transaction_id = transaction.id
                request.status = 'completed'
        else:
            request.status = 'rejected'
        
        self.db.flush()
        return request
    
    def get_refund_request(self, request_id: int) -> Optional[RefundRequest]:
        return self.db.query(RefundRequest).filter(RefundRequest.id == request_id).first()
    
    def get_customer_refund_requests(self, customer_id: int, status: Optional[str] = None,
                                       limit: int = 50, offset: int = 0) -> List[RefundRequest]:
        query = self.db.query(RefundRequest).filter(
            RefundRequest.customer_id == customer_id
        )
        if status:
            query = query.filter(RefundRequest.status == status)
        return query.order_by(RefundRequest.created_at.desc()).offset(offset).limit(limit).all()
    
    def get_pending_refund_requests(self, limit: int = 50, offset: int = 0) -> List[RefundRequest]:
        return self.db.query(RefundRequest).filter(
            RefundRequest.status == 'pending'
        ).order_by(RefundRequest.created_at.desc()).offset(offset).limit(limit).all()
    
    def check_refund_eligibility(self, order_id: int) -> dict:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        is_eligible = False
        reason = ""
        days_since_completion = None
        
        if order.status not in ['completed', 'reviewed', 'cancelled']:
            reason = f"订单状态为{order.status}，无法申请退款"
        elif order.actual_paid <= 0:
            reason = "该订单未支付任何金额"
        else:
            if order.actual_end_time:
                days_since_completion = (datetime.utcnow() - order.actual_end_time).days
            elif order.cancelled_at:
                days_since_completion = (datetime.utcnow() - order.cancelled_at).days
            
            if days_since_completion is not None and days_since_completion > Config.REFUND_REQUEST_DAYS_LIMIT:
                reason = f"退款申请已超过期限，订单完成超过{Config.REFUND_REQUEST_DAYS_LIMIT}天"
            else:
                is_eligible = True
                reason = "可以申请退款"
        
        return {
            'order_id': order_id,
            'is_eligible': is_eligible,
            'reason': reason,
            'max_refund_amount': order.actual_paid,
            'days_since_completion': days_since_completion,
            'refund_days_limit': Config.REFUND_REQUEST_DAYS_LIMIT
        }
