from datetime import datetime
from sqlalchemy.orm import Session
from typing import Optional, List, Dict, Any
import json

from models import AuditLog, User
from config import Config


class AuditService:
    def __init__(self, db_session: Session):
        self.db = db_session
    
    def log_action(self, user_id: Optional[int], action: str, 
                   resource_type: Optional[str] = None,
                   resource_id: Optional[int] = None,
                   old_values: Optional[Dict[str, Any]] = None,
                   new_values: Optional[Dict[str, Any]] = None,
                   ip_address: Optional[str] = None,
                   user_agent: Optional[str] = None,
                   request_path: Optional[str] = None,
                   request_method: Optional[str] = None) -> AuditLog:
        
        user_role = None
        if user_id:
            user = self.db.query(User).filter(User.id == user_id).first()
            if user:
                user_role = user.role
        
        audit_log = AuditLog(
            user_id=user_id,
            user_role=user_role,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            old_values=json.dumps(old_values, ensure_ascii=False) if old_values else None,
            new_values=json.dumps(new_values, ensure_ascii=False) if new_values else None,
            ip_address=ip_address,
            user_agent=user_agent,
            request_path=request_path,
            request_method=request_method
        )
        
        self.db.add(audit_log)
        self.db.flush()
        
        return audit_log
    
    def get_audit_logs(self, user_id: Optional[int] = None,
                        action: Optional[str] = None,
                        resource_type: Optional[str] = None,
                        start_time: Optional[datetime] = None,
                        end_time: Optional[datetime] = None,
                        limit: int = 100,
                        offset: int = 0) -> List[AuditLog]:
        query = self.db.query(AuditLog)
        
        if user_id:
            query = query.filter(AuditLog.user_id == user_id)
        if action:
            query = query.filter(AuditLog.action == action)
        if resource_type:
            query = query.filter(AuditLog.resource_type == resource_type)
        if start_time:
            query = query.filter(AuditLog.created_at >= start_time)
        if end_time:
            query = query.filter(AuditLog.created_at <= end_time)
        
        return query.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit).all()
    
    def get_user_actions_summary(self, user_id: int, 
                                  days: int = 30) -> Dict[str, int]:
        from sqlalchemy import func
        
        start_time = datetime.utcnow() - timedelta(days=days)
        
        result = self.db.query(
            AuditLog.action,
            func.count(AuditLog.id).label('count')
        ).filter(
            AuditLog.user_id == user_id,
            AuditLog.created_at >= start_time
        ).group_by(AuditLog.action).all()
        
        return {row.action: row.count for row in result}
