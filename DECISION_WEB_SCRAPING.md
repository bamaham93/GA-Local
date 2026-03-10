# Decision: Web Scraping Architecture

## Question
Should I move the web scraping out of real time into a job that is scheduled to happen every so often? When? How? Celery? Redis?

## Answer: YES - Use Django Management Command + External Scheduler

### Decision Summary
✅ **Move to scheduled job** - Improves performance and reliability  
✅ **Use Django management command** - Simple, no new dependencies  
✅ **Schedule with cron/systemd** - Proven, reliable, easy to monitor  
❌ **Don't use Celery/Redis** - Overkill for this single simple task

## Implementation

### What Was Built
1. **Management Command**: `python manage.py update_website_listings`
   - Scrapes standard and clearance shed listings
   - Updates Django cache with configurable timeout
   - Proper error handling and logging

2. **Email Report Command**: `python manage.py send_listings_report`
   - Sends weekly email with inventory discrepancies
   - Lists sheds only on website (not in inventory)
   - Lists sheds only in inventory (not on website)
   - Sends to same email as sold shed notifications
   - Only runs on Sundays (can be forced with --force flag)

3. **Updated Views**: Now serve from cache first
   - Fast response times (no blocking HTTP requests)
   - Graceful fallback if cache empty
   - Warning logs when fallback occurs

4. **Documentation**: Comprehensive setup guide
   - Multiple scheduling options
   - Monitoring and troubleshooting
   - Future enhancement paths

### Recommended Schedule
```cron
# Update cache daily at 2 AM (after business hours)
0 2 * * * cd /path/to/GA-Local && /path/to/venv/bin/python greenacres/manage.py update_website_listings --timeout 86400

# Send weekly report every Sunday at 2:05 AM
5 2 * * 0 cd /path/to/GA-Local && /path/to/venv/bin/python greenacres/manage.py send_listings_report
```

## Why Not Celery/Redis?

### Current Requirements
- **Two tasks**: Web scraping (daily) and email reports (weekly)
- **Simple schedule**: Daily at 2 AM, weekly on Sundays
- **Low complexity**: No dependencies between tasks
- **No scaling needs**: Single server deployment

### Celery/Redis Would Add
- ❌ 2 new dependencies (Celery + message broker)
- ❌ Additional services to monitor and maintain
- ❌ More complex deployment
- ❌ Increased infrastructure costs
- ❌ Steeper learning curve

### Management Command + Cron Provides
- ✅ Zero new dependencies
- ✅ Simple, proven technology
- ✅ Easy to understand and debug
- ✅ OS-level monitoring (systemd, cron logs)
- ✅ Immediate deployment

## When to Consider Celery/Redis

Consider upgrading to Celery/Redis/Django Q when you need:

1. **Multiple background tasks**
   - PDF generation
   - Email sending
   - Report generation
   - Data export jobs

2. **Complex scheduling**
   - Variable schedules based on data
   - Task chaining (do X, then Y, then Z)
   - Dynamic task creation from user actions

3. **Scale requirements**
   - Multiple worker processes
   - Task prioritization
   - Distributed task processing

4. **Advanced features**
   - Retry with exponential backoff
   - Task result storage
   - Progress tracking for long-running tasks
   - Webhooks on completion

## Current vs. Future Architecture

### Current (Implemented)
```
┌─────────────┐
│ Cron/Systemd│
└──────┬──────┘
       │ Every 5 min
       ▼
┌─────────────────────────┐
│ Management Command      │
│ update_website_listings │
└──────────┬──────────────┘
           │
           ▼
┌──────────────────┐
│ Django Cache     │
│ (5 min timeout)  │
└─────────┬────────┘
          │
          ▼
┌──────────────────┐
│ View renders     │
│ from cache       │
└──────────────────┘
```

### Future (If Needed)
```
┌────────────────┐
│ Celery Beat    │
│ (scheduler)    │
└───────┬────────┘
        │
        ▼
┌────────────────┐     ┌──────────────┐
│ Redis Queue    │────▶│ Celery Worker│
└────────────────┘     └──────┬───────┘
        ▲                     │
        │                     ▼
┌───────┴─────────┐   ┌──────────────┐
│ Other tasks:    │   │ Django Cache │
│ - PDFs          │   └──────────────┘
│ - Emails        │
│ - Reports       │
└─────────────────┘
```

## Migration Path (If Needed Later)

1. Install dependencies:
   ```bash
   pip install celery redis django-celery-beat
   ```

2. Create Celery app:
   ```python
   # greenacres/celery.py
   from celery import Celery
   app = Celery('greenacres')
   app.config_from_object('django.conf:settings', namespace='CELERY')
   app.autodiscover_tasks()
   ```

3. Convert command to task:
   ```python
   # webtools/tasks.py
   from celery import shared_task
   from .InventoryInterface import get_website_listings
   
   @shared_task
   def update_website_listings():
       website_data = get_website_listings()
       cache.set("website_data", website_data, timeout=300)
   ```

4. Schedule with Celery Beat:
   ```python
   # settings.py
   CELERY_BEAT_SCHEDULE = {
       'update-listings': {
           'task': 'webtools.tasks.update_website_listings',
           'schedule': 300.0,  # 5 minutes
       },
   }
   ```

But this is **NOT needed now** - the current solution is appropriate for the requirements.

## Benefits of Current Solution

1. **Performance**: Views respond instantly from cache
2. **Reliability**: Scraping failures don't block users
3. **Simplicity**: Easy to understand and maintain
4. **Flexibility**: Cache and scrape schedules are independent
5. **Monitoring**: Easy to check cron/systemd logs
6. **Cost**: Zero additional infrastructure

## Conclusion

**The implemented solution (management command + cron) is the right choice** for the current requirements. It's simple, reliable, and maintainable. Only consider Celery/Redis when you have multiple background tasks and need advanced scheduling features.

The implementation is **production-ready** and can be deployed immediately.
