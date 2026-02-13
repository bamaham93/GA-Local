"""
Notification service for creating and managing user notifications.
"""
from typing import Optional, List
from django.contrib.auth.models import User
from django.db.models import Model, QuerySet
from .models import Notification


class NotificationService:
    """Service layer for notification CRUD operations."""
    
    @staticmethod
    def create(
        message: str,
        severity: str = Notification.Severity.INFO,
        category: str = "general",
        user: Optional[User] = None,
        context_object: Optional[Model] = None,
    ) -> Notification:
        """
        Create a new notification.
        
        Args:
            message: The notification message
            severity: One of 'info', 'warning', 'error'
            category: Category for filtering/grouping
            user: User to notify (None for system-wide)
            context_object: Related model instance
            
        Returns:
            Created Notification instance
        """
        notification = Notification(
            message=message,
            severity=severity,
            category=category,
            user=user,
        )
        
        if context_object:
            notification.context_object = context_object
        
        notification.save()
        return notification
    
    @staticmethod
    def get_active(
        user: Optional[User] = None,
        category: Optional[str] = None,
        severity: Optional[str] = None,
    ) -> QuerySet[Notification]:
        """
        Get active (non-dismissed) notifications.
        
        Args:
            user: Filter by user (None for system-wide only)
            category: Filter by category
            severity: Filter by severity
            
        Returns:
            QuerySet of active notifications
        """
        from django.db.models import Q
        
        queryset = Notification.objects.filter(dismissed=False)
        
        if user is not None:
            # Get user-specific OR system-wide notifications
            queryset = queryset.filter(Q(user=user) | Q(user__isnull=True))
        else:
            # Only system-wide
            queryset = queryset.filter(user__isnull=True)
        
        if category:
            queryset = queryset.filter(category=category)
        
        if severity:
            queryset = queryset.filter(severity=severity)
        
        return queryset
    
    @staticmethod
    def dismiss(notification_id: int) -> bool:
        """
        Dismiss a notification by ID.
        
        Args:
            notification_id: ID of the notification
            
        Returns:
            True if dismissed, False if not found
        """
        try:
            notification = Notification.objects.get(id=notification_id)
            notification.dismiss()
            return True
        except Notification.DoesNotExist:
            return False
    
    @staticmethod
    def dismiss_all(
        user: Optional[User] = None,
        category: Optional[str] = None,
    ) -> int:
        """
        Dismiss multiple notifications at once.
        
        Args:
            user: User whose notifications to dismiss
            category: Dismiss only this category
            
        Returns:
            Number of notifications dismissed
        """
        from django.utils import timezone
        
        queryset = Notification.objects.filter(dismissed=False)
        
        if user is not None:
            queryset = queryset.filter(user=user)
        
        if category:
            queryset = queryset.filter(category=category)
        
        count = queryset.update(
            dismissed=True,
            dismissed_at=timezone.now()
        )
        return count
    
    @staticmethod
    def get_count(
        user: Optional[User] = None,
        category: Optional[str] = None,
    ) -> int:
        """
        Get count of active notifications.
        
        Args:
            user: Filter by user
            category: Filter by category
            
        Returns:
            Count of active notifications
        """
        return NotificationService.get_active(
            user=user,
            category=category
        ).count()
