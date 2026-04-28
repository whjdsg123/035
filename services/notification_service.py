from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from typing import Optional, List
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from models import Message, TodoItem, Order, User
from config import Config


class NotificationService:
    def __init__(self, db_session: Session):
        self.db = db_session
    
    def create_message(self, user_id: int, message_type: str, title: str, content: str,
                        related_order_id: Optional[int] = None,
                        related_type: Optional[str] = None,
                        scheduled_send_time: Optional[datetime] = None) -> Message:
        message = Message(
            user_id=user_id,
            message_type=message_type,
            title=title,
            content=content,
            related_order_id=related_order_id,
            related_type=related_type,
            scheduled_send_time=scheduled_send_time,
            is_read=False,
            is_email_sent=False
        )
        
        self.db.add(message)
        self.db.flush()
        
        return message
    
    def create_todo(self, user_id: int, title: str, description: Optional[str] = None,
                     assignee_id: Optional[int] = None,
                     priority: str = 'medium',
                     related_order_id: Optional[int] = None,
                     related_type: Optional[str] = None,
                     due_date: Optional[datetime] = None) -> TodoItem:
        todo = TodoItem(
            user_id=user_id,
            assignee_id=assignee_id,
            title=title,
            description=description,
            priority=priority,
            related_order_id=related_order_id,
            related_type=related_type,
            due_date=due_date,
            status='pending'
        )
        
        self.db.add(todo)
        self.db.flush()
        
        return todo
    
    def send_appointment_reminder(self, order_id: int) -> List[Message]:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        messages = []
        
        customer_user = self.db.query(User).join(
            'customer_profile'
        ).filter(
            User.customer_profile.has(id=order.customer_id)
        ).first()
        
        if customer_user:
            reminder_time = order.scheduled_start_time - timedelta(
                hours=Config.NOTIFICATION_REMINDER_HOURS
            )
            
            title = f"服务上门提醒 - 订单{order.order_number}"
            content = f"尊敬的客户，您预约的服务将于{order.scheduled_start_time.strftime('%Y-%m-%d %H:%M')}上门。\n"
            content += f"服务地址：{order.service_address}\n"
            if order.worker_id:
                content += f"家政员：{order.worker.user.name if order.worker.user else '待分配'}\n"
            content += f"如有特殊需求，请提前联系客服。"
            
            message = self.create_message(
                user_id=customer_user.id,
                message_type='reminder',
                title=title,
                content=content,
                related_order_id=order_id,
                related_type='appointment',
                scheduled_send_time=reminder_time
            )
            messages.append(message)
        
        if order.worker_id:
            worker_user = self.db.query(User).join(
                'worker_profile'
            ).filter(
                User.worker_profile.has(id=order.worker_id)
            ).first()
            
            if worker_user:
                title = f"服务任务提醒 - 订单{order.order_number}"
                content = f"您有服务任务即将开始。\n"
                content += f"服务时间：{order.scheduled_start_time.strftime('%Y-%m-%d %H:%M')} - {order.scheduled_end_time.strftime('%H:%M')}\n"
                content += f"服务地址：{order.service_address}\n"
                content += f"请准时到达，做好服务准备。"
                
                message = self.create_message(
                    user_id=worker_user.id,
                    message_type='reminder',
                    title=title,
                    content=content,
                    related_order_id=order_id,
                    related_type='appointment',
                    scheduled_send_time=reminder_time
                )
                messages.append(message)
        
        self.db.flush()
        return messages
    
    def send_reschedule_notification(self, order_id: int, 
                                      old_start_time: datetime,
                                      old_end_time: datetime,
                                      new_start_time: datetime,
                                      new_end_time: datetime,
                                      rescheduled_by: str) -> List[Message]:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        messages = []
        
        customer_user = self.db.query(User).join(
            'customer_profile'
        ).filter(
            User.customer_profile.has(id=order.customer_id)
        ).first()
        
        if customer_user:
            title = f"订单改约通知 - 订单{order.order_number}"
            content = f"您的订单已被改约。\n"
            content += f"改约人：{rescheduled_by}\n"
            content += f"原时间：{old_start_time.strftime('%Y-%m-%d %H:%M')} - {old_end_time.strftime('%H:%M')}\n"
            content += f"新时间：{new_start_time.strftime('%Y-%m-%d %H:%M')} - {new_end_time.strftime('%H:%M')}\n"
            content += f"如有疑问，请联系客服。"
            
            message = self.create_message(
                user_id=customer_user.id,
                message_type='notification',
                title=title,
                content=content,
                related_order_id=order_id,
                related_type='reschedule'
            )
            messages.append(message)
        
        if order.worker_id:
            worker_user = self.db.query(User).join(
                'worker_profile'
            ).filter(
                User.worker_profile.has(id=order.worker_id)
            ).first()
            
            if worker_user:
                title = f"服务任务改约通知 - 订单{order.order_number}"
                content = f"您的服务任务已被改约。\n"
                content += f"改约人：{rescheduled_by}\n"
                content += f"原时间：{old_start_time.strftime('%Y-%m-%d %H:%M')} - {old_end_time.strftime('%H:%M')}\n"
                content += f"新时间：{new_start_time.strftime('%Y-%m-%d %H:%M')} - {new_end_time.strftime('%H:%M')}\n"
                content += f"请按时到达新的服务时间。"
                
                message = self.create_message(
                    user_id=worker_user.id,
                    message_type='notification',
                    title=title,
                    content=content,
                    related_order_id=order_id,
                    related_type='reschedule'
                )
                messages.append(message)
        
        self.db.flush()
        return messages
    
    def create_service_report_todo(self, order_id: int) -> TodoItem:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        if not order.worker_id:
            raise ValueError("该订单未分配家政员")
        
        worker_user = self.db.query(User).join(
            'worker_profile'
        ).filter(
            User.worker_profile.has(id=order.worker_id)
        ).first()
        
        if not worker_user:
            raise ValueError("未找到家政员用户")
        
        due_date = datetime.utcnow() + timedelta(hours=24)
        
        todo = self.create_todo(
            user_id=worker_user.id,
            assignee_id=worker_user.id,
            title=f"填写服务报告 - 订单{order.order_number}",
            description=f"订单{order.order_number}已完成，请在24小时内填写服务报告。\n"
                       f"服务时间：{order.scheduled_start_time.strftime('%Y-%m-%d %H:%M')}\n"
                       f"服务地址：{order.service_address}",
            priority='high',
            related_order_id=order_id,
            related_type='service_report',
            due_date=due_date
        )
        
        title = f"待办提醒：请填写服务报告 - 订单{order.order_number}"
        content = f"您有一个待办任务需要处理。\n"
        content += f"任务：填写服务报告\n"
        content += f"订单：{order.order_number}\n"
        content += f"截止时间：{due_date.strftime('%Y-%m-%d %H:%M')}\n"
        content += f"请及时完成。"
        
        self.create_message(
            user_id=worker_user.id,
            message_type='notification',
            title=title,
            content=content,
            related_order_id=order_id,
            related_type='service_report'
        )
        
        self.db.flush()
        return todo
    
    def mark_message_read(self, message_id: int) -> Message:
        message = self.db.query(Message).filter(Message.id == message_id).first()
        if not message:
            raise ValueError("消息不存在")
        
        message.is_read = True
        message.read_at = datetime.utcnow()
        
        self.db.flush()
        return message
    
    def mark_todo_completed(self, todo_id: int) -> TodoItem:
        todo = self.db.query(TodoItem).filter(TodoItem.id == todo_id).first()
        if not todo:
            raise ValueError("待办事项不存在")
        
        todo.status = 'completed'
        todo.completed_at = datetime.utcnow()
        
        self.db.flush()
        return todo
    
    def get_user_messages(self, user_id: int, is_read: Optional[bool] = None,
                           message_type: Optional[str] = None,
                           limit: int = 50, offset: int = 0) -> List[Message]:
        query = self.db.query(Message).filter(Message.user_id == user_id)
        
        if is_read is not None:
            query = query.filter(Message.is_read == is_read)
        if message_type:
            query = query.filter(Message.message_type == message_type)
        
        return query.order_by(Message.created_at.desc()).offset(offset).limit(limit).all()
    
    def get_user_todos(self, user_id: int, status: Optional[str] = None,
                        assignee_id: Optional[int] = None,
                        limit: int = 50, offset: int = 0) -> List[TodoItem]:
        query = self.db.query(TodoItem).filter(TodoItem.user_id == user_id)
        
        if status:
            query = query.filter(TodoItem.status == status)
        if assignee_id:
            query = query.filter(TodoItem.assignee_id == assignee_id)
        
        return query.order_by(TodoItem.due_date.asc(), TodoItem.created_at.desc()).offset(offset).limit(limit).all()
    
    def get_unread_message_count(self, user_id: int) -> int:
        return self.db.query(Message).filter(
            Message.user_id == user_id,
            Message.is_read == False
        ).count()
    
    def get_pending_todo_count(self, user_id: int) -> int:
        return self.db.query(TodoItem).filter(
            TodoItem.user_id == user_id,
            TodoItem.status == 'pending'
        ).count()
    
    def send_email(self, to_email: str, subject: str, body: str, 
                   is_html: bool = False) -> bool:
        try:
            msg = MIMEMultipart()
            msg['From'] = Config.MAIL_DEFAULT_SENDER
            msg['To'] = to_email
            msg['Subject'] = subject
            
            if is_html:
                msg.attach(MIMEText(body, 'html'))
            else:
                msg.attach(MIMEText(body, 'plain'))
            
            with smtplib.SMTP(Config.MAIL_SERVER, Config.MAIL_PORT) as server:
                if Config.MAIL_USE_TLS:
                    server.starttls()
                server.login(Config.MAIL_USERNAME, Config.MAIL_PASSWORD)
                server.sendmail(Config.MAIL_DEFAULT_SENDER, to_email, msg.as_string())
            
            return True
        except Exception as e:
            print(f"发送邮件失败: {e}")
            return False
    
    def process_scheduled_messages(self) -> int:
        now = datetime.utcnow()
        
        messages = self.db.query(Message).filter(
            Message.is_email_sent == False,
            Message.email_retry_count < Message.email_max_retries
        ).filter(
            (Message.scheduled_send_time <= now) | 
            (Message.next_retry_at <= now)
        ).all()
        
        sent_count = 0
        for message in messages:
            user = self.db.query(User).filter(User.id == message.user_id).first()
            if user and user.email:
                try:
                    sent = self.send_email(user.email, message.title, message.content)
                    if sent:
                        message.is_email_sent = True
                        message.email_sent_at = now
                        message.email_last_error = None
                        message.next_retry_at = None
                        sent_count += 1
                    else:
                        self._handle_email_failure(message, now)
                except Exception as e:
                    self._handle_email_failure(message, now, str(e))
        
        self.db.flush()
        return sent_count
    
    def _handle_email_failure(self, message: Message, now: datetime, error_msg: Optional[str] = None):
        message.email_retry_count += 1
        message.email_last_error = error_msg or "发送失败"
        
        if message.email_retry_count < message.email_max_retries:
            retry_intervals = Config.EMAIL_RETRY_INTERVALS
            retry_index = min(message.email_retry_count - 1, len(retry_intervals) - 1)
            retry_minutes = retry_intervals[retry_index]
            message.next_retry_at = now + timedelta(minutes=retry_minutes)
        else:
            message.next_retry_at = None
    
    def get_failed_emails(self) -> List[Message]:
        return self.db.query(Message).filter(
            Message.is_email_sent == False,
            Message.email_retry_count >= Message.email_max_retries
        ).order_by(Message.created_at.desc()).all()
    
    def retry_failed_email(self, message_id: int) -> tuple:
        message = self.db.query(Message).filter(Message.id == message_id).first()
        if not message:
            raise ValueError("消息不存在")
        
        if message.is_email_sent:
            return True, "邮件已成功发送"
        
        user = self.db.query(User).filter(User.id == message.user_id).first()
        if not user or not user.email:
            raise ValueError("用户不存在或无邮箱")
        
        now = datetime.utcnow()
        
        try:
            sent = self.send_email(user.email, message.title, message.content)
            if sent:
                message.is_email_sent = True
                message.email_sent_at = now
                message.email_last_error = None
                message.next_retry_at = None
                self.db.flush()
                return True, "发送成功"
            else:
                return False, "发送失败"
        except Exception as e:
            return False, f"发送失败: {str(e)}"
    
    def reset_email_retry(self, message_id: int) -> Message:
        message = self.db.query(Message).filter(Message.id == message_id).first()
        if not message:
            raise ValueError("消息不存在")
        
        message.email_retry_count = 0
        message.email_last_error = None
        message.next_retry_at = datetime.utcnow()
        message.is_email_sent = False
        message.email_sent_at = None
        
        self.db.flush()
        return message
    
    def send_order_status_notification(self, order_id: int, status: str) -> List[Message]:
        order = self.db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise ValueError("订单不存在")
        
        messages = []
        
        status_messages = {
            'confirmed': {
                'title': f"订单确认通知 - 订单{order.order_number}",
                'content': f"您的订单已确认。\n订单号：{order.order_number}\n服务时间：{order.scheduled_start_time.strftime('%Y-%m-%d %H:%M')}\n服务地址：{order.service_address}"
            },
            'assigned': {
                'title': f"家政员已分配 - 订单{order.order_number}",
                'content': f"您的订单已分配家政员。\n订单号：{order.order_number}\n家政员：{order.worker.user.name if order.worker and order.worker.user else '已分配'}\n服务时间：{order.scheduled_start_time.strftime('%Y-%m-%d %H:%M')}"
            },
            'completed': {
                'title': f"服务完成通知 - 订单{order.order_number}",
                'content': f"您的服务已完成。\n订单号：{order.order_number}\n服务金额：¥{order.total_amount}\n请对本次服务进行评价。"
            },
            'cancelled': {
                'title': f"订单取消通知 - 订单{order.order_number}",
                'content': f"您的订单已取消。\n订单号：{order.order_number}\n取消原因：{order.cancellation_reason or '未说明'}\n如有疑问，请联系客服。"
            }
        }
        
        if status in status_messages:
            msg_info = status_messages[status]
            
            customer_user = self.db.query(User).join(
                'customer_profile'
            ).filter(
                User.customer_profile.has(id=order.customer_id)
            ).first()
            
            if customer_user:
                message = self.create_message(
                    user_id=customer_user.id,
                    message_type='notification',
                    title=msg_info['title'],
                    content=msg_info['content'],
                    related_order_id=order_id,
                    related_type='order_status'
                )
                messages.append(message)
        
        self.db.flush()
        return messages
