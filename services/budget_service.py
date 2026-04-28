from datetime import datetime
from sqlalchemy.orm import Session
from typing import Optional, List
import uuid

from models import Order, CustomerProfile, Transaction, ServiceCategory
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
