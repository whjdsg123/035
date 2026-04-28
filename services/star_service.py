from datetime import datetime
from sqlalchemy.orm import Session
from typing import Optional, List, Tuple
from sqlalchemy import func

from models import WorkerProfile, Review, StarApplication, User
from config import Config


class StarService:
    def __init__(self, db_session: Session):
        self.db = db_session
    
    def calculate_text_similarity(self, text1: str, text2: str) -> float:
        if not text1 or not text2:
            return 0.0
        
        text1 = text1.lower()
        text2 = text2.lower()
        
        words1 = set(text1.split())
        words2 = set(text2.split())
        
        if not words1 or not words2:
            return 0.0
        
        intersection = words1.intersection(words2)
        union = words1.union(words2)
        
        jaccard_similarity = len(intersection) / len(union)
        
        if len(text1) > 0 and len(text2) > 0:
            if text1 == text2:
                return 1.0
            
            min_length = min(len(text1), len(text2))
            matching_chars = 0
            for i in range(min_length):
                if text1[i] == text2[i]:
                    matching_chars += 1
            
            char_similarity = matching_chars / min_length
            combined_similarity = (jaccard_similarity * 0.6 + char_similarity * 0.4)
        else:
            combined_similarity = jaccard_similarity
        
        return combined_similarity
    
    def check_duplicate_review(self, review_id: int) -> Tuple[bool, float, Optional[Review]]:
        review = self.db.query(Review).filter(Review.id == review_id).first()
        if not review:
            raise ValueError("评价不存在")
        
        if not review.comment or len(review.comment.strip()) < 10:
            return False, 0.0, None
        
        existing_reviews = self.db.query(Review).filter(
            Review.worker_id == review.worker_id,
            Review.id != review_id,
            Review.comment != None
        ).all()
        
        max_similarity = 0.0
        most_similar_review = None
        
        for existing in existing_reviews:
            if existing.comment:
                similarity = self.calculate_text_similarity(review.comment, existing.comment)
                if similarity > max_similarity:
                    max_similarity = similarity
                    most_similar_review = existing
        
        is_duplicate = max_similarity >= Config.REVIEW_DUPLICATE_THRESHOLD
        
        return is_duplicate, max_similarity, most_similar_review
    
    def verify_review(self, review_id: int) -> Review:
        review = self.db.query(Review).filter(Review.id == review_id).first()
        if not review:
            raise ValueError("评价不存在")
        
        if review.is_verified:
            return review
        
        is_duplicate, similarity, similar_review = self.check_duplicate_review(review_id)
        
        review.is_verified = True
        review.is_duplicate = is_duplicate
        review.duplicate_similarity = similarity
        
        if not is_duplicate:
            review.is_approved = True
            self._update_worker_ratings(review.worker_id)
        
        self.db.flush()
        
        return review
    
    def _update_worker_ratings(self, worker_id: int):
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
    
    def check_star_eligibility(self, worker_id: int) -> dict:
        worker = self.db.query(WorkerProfile).filter(
            WorkerProfile.id == worker_id
        ).first()
        if not worker:
            raise ValueError("家政员不存在")
        
        current_star = worker.star_rating
        next_star = current_star + 1
        
        result = self.db.query(
            func.count(Review.id).label('review_count'),
            func.avg(Review.rating).label('avg_rating')
        ).filter(
            Review.worker_id == worker_id,
            Review.is_approved == True
        ).first()
        
        review_count = int(result.review_count or 0)
        avg_rating = float(result.avg_rating or 0.0)
        
        eligibility = {
            'worker_id': worker_id,
            'current_star': current_star,
            'next_star': next_star,
            'review_count': review_count,
            'average_rating': round(avg_rating, 2),
            'can_upgrade': False,
            'requirements': {}
        }
        
        if next_star <= 5:
            thresholds = Config.STAR_RATING_THRESHOLDS.get(next_star, {})
            min_reviews = thresholds.get('min_reviews', 0)
            min_avg_rating = thresholds.get('min_avg_rating', 0.0)
            
            eligibility['requirements'] = {
                'min_reviews': min_reviews,
                'min_avg_rating': min_avg_rating
            }
            
            meets_reviews = review_count >= min_reviews
            meets_rating = avg_rating >= min_avg_rating
            
            eligibility['meets_reviews'] = meets_reviews
            eligibility['meets_rating'] = meets_rating
            eligibility['can_upgrade'] = meets_reviews and meets_rating
        
        return eligibility
    
    def submit_star_application(self, worker_id: int) -> StarApplication:
        eligibility = self.check_star_eligibility(worker_id)
        
        if not eligibility['can_upgrade']:
            raise ValueError("不满足升星条件")
        
        existing_pending = self.db.query(StarApplication).filter(
            StarApplication.worker_id == worker_id,
            StarApplication.status == 'pending'
        ).first()
        
        if existing_pending:
            raise ValueError("已有待审核的升星申请")
        
        application = StarApplication(
            worker_id=worker_id,
            current_star=eligibility['current_star'],
            requested_star=eligibility['next_star'],
            review_count=eligibility['review_count'],
            average_rating=eligibility['average_rating'],
            status='pending'
        )
        
        self.db.add(application)
        self.db.flush()
        
        return application
    
    def review_star_application(self, application_id: int, reviewer_id: int,
                                  approve: bool, review_notes: Optional[str] = None) -> StarApplication:
        application = self.db.query(StarApplication).filter(
            StarApplication.id == application_id
        ).first()
        if not application:
            raise ValueError("申请不存在")
        
        if application.status != 'pending':
            raise ValueError(f"申请状态为{application.status}，无法审核")
        
        reviewer = self.db.query(User).filter(
            User.id == reviewer_id,
            User.role.in_(['manager', 'admin'])
        ).first()
        if not reviewer:
            raise ValueError("只有经理或管理员可以审核升星申请")
        
        application.reviewer_id = reviewer_id
        application.review_notes = review_notes
        application.reviewed_at = datetime.utcnow()
        
        if approve:
            application.status = 'approved'
            
            worker = self.db.query(WorkerProfile).filter(
                WorkerProfile.id == application.worker_id
            ).first()
            if worker:
                worker.star_rating = application.requested_star
        else:
            application.status = 'rejected'
        
        self.db.flush()
        
        return application
    
    def get_worker_star_info(self, worker_id: int) -> dict:
        worker = self.db.query(WorkerProfile).filter(
            WorkerProfile.id == worker_id
        ).first()
        if not worker:
            raise ValueError("家政员不存在")
        
        result = self.db.query(
            func.count(Review.id).label('review_count'),
            func.avg(Review.rating).label('avg_rating')
        ).filter(
            Review.worker_id == worker_id,
            Review.is_approved == True
        ).first()
        
        review_count = int(result.review_count or 0)
        avg_rating = float(result.avg_rating or 0.0)
        
        pending_applications = self.db.query(StarApplication).filter(
            StarApplication.worker_id == worker_id,
            StarApplication.status == 'pending'
        ).all()
        
        return {
            'worker_id': worker_id,
            'star_rating': worker.star_rating,
            'total_orders': worker.total_orders,
            'completed_orders': worker.completed_orders,
            'approved_review_count': review_count,
            'average_rating': round(avg_rating, 2),
            'has_pending_application': len(pending_applications) > 0,
            'pending_application_id': pending_applications[0].id if pending_applications else None
        }
    
    def get_pending_applications(self, limit: int = 50, offset: int = 0) -> List[StarApplication]:
        return self.db.query(StarApplication).filter(
            StarApplication.status == 'pending'
        ).order_by(StarApplication.submitted_at.desc()).offset(offset).limit(limit).all()
    
    def get_worker_applications(self, worker_id: int, limit: int = 50, offset: int = 0) -> List[StarApplication]:
        return self.db.query(StarApplication).filter(
            StarApplication.worker_id == worker_id
        ).order_by(StarApplication.submitted_at.desc()).offset(offset).limit(limit).all()
    
    def approve_verified_review(self, review_id: int, reviewer_id: int,
                                 approve: bool) -> Review:
        review = self.db.query(Review).filter(Review.id == review_id).first()
        if not review:
            raise ValueError("评价不存在")
        
        if not review.is_verified:
            raise ValueError("评价未经过系统查重")
        
        if review.is_approved:
            raise ValueError("评价已审核通过")
        
        reviewer = self.db.query(User).filter(
            User.id == reviewer_id,
            User.role.in_(['manager', 'admin'])
        ).first()
        if not reviewer:
            raise ValueError("只有经理或管理员可以审核评价")
        
        review.is_approved = approve
        
        if approve:
            self._update_worker_ratings(review.worker_id)
        
        self.db.flush()
        
        return review
    
    def demote_worker_star(self, worker_id: int, reviewer_id: int,
                            new_star: int, reason: str) -> WorkerProfile:
        if new_star < 1 or new_star > 5:
            raise ValueError("星级必须在1-5之间")
        
        reviewer = self.db.query(User).filter(
            User.id == reviewer_id,
            User.role.in_(['manager', 'admin'])
        ).first()
        if not reviewer:
            raise ValueError("只有经理或管理员可以执行降星操作")
        
        worker = self.db.query(WorkerProfile).filter(
            WorkerProfile.id == worker_id
        ).first()
        if not worker:
            raise ValueError("家政员不存在")
        
        if worker.star_rating <= new_star:
            raise ValueError(f"当前星级({worker.star_rating})不高于目标星级({new_star})，无需降星")
        
        old_star = worker.star_rating
        worker.star_rating = new_star
        
        audit_service = None
        try:
            from services.audit_service import AuditService
            audit_service = AuditService(self.db)
            audit_service.log_action(
                user_id=reviewer_id,
                action='worker_demote_star',
                resource_type='worker_profile',
                resource_id=worker_id,
                old_values={'star_rating': old_star},
                new_values={'star_rating': new_star, 'reason': reason}
            )
        except ImportError:
            pass
        
        self.db.flush()
        return worker
    
    def get_worker_demotion_history(self, worker_id: int):
        from models import AuditLog
        return self.db.query(AuditLog).filter(
            AuditLog.resource_type == 'worker_profile',
            AuditLog.resource_id == worker_id,
            AuditLog.action == 'worker_demote_star'
        ).order_by(AuditLog.created_at.desc()).all()
