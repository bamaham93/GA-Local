# Web Scraping Scheduled Job

This document explains how to set up and use the scheduled web scraping job for updating website listings.

## Overview

The `update_website_listings` management command scrapes the Green Acres website for current shed listings (both standard and clearance) and stores the results in Django's cache. This decouples the expensive scraping operation from HTTP request handling, keeping the web interface fast and responsive.

## Running the Command

### Basic Usage

```bash
python manage.py update_website_listings
```

This will:
1. Scrape both standard and clearance shed listings
2. Store results in the cache with a 5-minute timeout (default)
3. Display a summary of results

### With Custom Timeout

```bash
python manage.py update_website_listings --timeout 600
```

This sets a 10-minute cache timeout (600 seconds).

## Scheduling Options

### Option 1: Cron (Linux/macOS)

Add to your crontab (`crontab -e`):

```cron
# Update website listings every 5 minutes
*/5 * * * * cd /path/to/GA-Local && /path/to/venv/bin/python greenacres/manage.py update_website_listings >> /var/log/ga-local/scraping.log 2>&1

# Or with custom timeout (10 minutes cache, run every 5 minutes)
*/5 * * * * cd /path/to/GA-Local && /path/to/venv/bin/python greenacres/manage.py update_website_listings --timeout 600 >> /var/log/ga-local/scraping.log 2>&1
```

### Option 2: Systemd Timer (Linux)

Create `/etc/systemd/system/ga-local-scraper.service`:

```ini
[Unit]
Description=GA-Local Website Listings Scraper
After=network.target

[Service]
Type=oneshot
User=www-data
WorkingDirectory=/path/to/GA-Local
Environment="DJANGO_SETTINGS_MODULE=greenacres.settings"
ExecStart=/path/to/venv/bin/python greenacres/manage.py update_website_listings
StandardOutput=journal
StandardError=journal
```

Create `/etc/systemd/system/ga-local-scraper.timer`:

```ini
[Unit]
Description=Run GA-Local scraper every 5 minutes
Requires=ga-local-scraper.service

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min
Unit=ga-local-scraper.service

[Install]
WantedBy=timers.target
```

Enable and start:

```bash
sudo systemctl enable ga-local-scraper.timer
sudo systemctl start ga-local-scraper.timer
sudo systemctl status ga-local-scraper.timer
```

### Option 3: Windows Task Scheduler

1. Open Task Scheduler
2. Create Basic Task
3. Trigger: Daily, repeat every 5 minutes
4. Action: Start a program
   - Program: `C:\path\to\venv\Scripts\python.exe`
   - Arguments: `greenacres\manage.py update_website_listings`
   - Start in: `C:\path\to\GA-Local`

### Option 4: Django Q or Celery (Future Enhancement)

For more sophisticated scheduling needs, consider:
- **Django Q**: Lightweight, uses existing Django database
- **Celery + Redis**: More powerful, requires additional infrastructure

Example with Django Q (not currently installed):
```python
# schedule.py
from django_q.tasks import schedule
from django_q.models import Schedule

Schedule.objects.create(
    name='update_website_listings',
    func='webtools.management.commands.update_website_listings.Command.handle',
    schedule_type=Schedule.MINUTES,
    minutes=5,
)
```

## Recommended Schedule

- **Frequency**: Every 5 minutes
- **Cache Timeout**: 5-10 minutes (allows some tolerance if scraper fails)
- **Rationale**: Website updates are not real-time critical, but users expect reasonably fresh data

## Monitoring and Troubleshooting

### Check Cache Status

In Django shell:
```python
from django.core.cache import cache
data = cache.get("website_data")
if data:
    print(f"Standard: {len(data.get('standard', []))} sheds")
    print(f"Clearance: {len(data.get('clearance', []))} sheds")
else:
    print("Cache is empty")
```

### View Logs

The command logs to Django's logger. Check your log files or system journal:

```bash
# If using systemd
journalctl -u ga-local-scraper.service -f

# If using cron
tail -f /var/log/ga-local/scraping.log
```

### Manual Cache Clear

```python
from django.core.cache import cache
cache.delete("website_data")
```

## Fallback Behavior

If the cache is empty (e.g., scraper hasn't run yet or failed), the web view will fall back to real-time scraping with a warning logged. This ensures the application continues to work even if the scheduled job is not set up, though with slower response times.

## Testing

Test the command:
```bash
python manage.py update_website_listings
```

Verify it runs successfully and the cache is populated.

## Security Considerations

- The command makes HTTP requests to external websites
- Ensure network connectivity and firewall rules allow outbound HTTPS
- Consider rate limiting if scraping frequency increases
- User-Agent headers are set to identify the scraper

## Future Enhancements

- Add retry logic for transient network failures
- Implement exponential backoff
- Add Prometheus metrics for monitoring
- Support for multiple cache backends (Redis, Memcached)
- Webhooks or notifications on scraping failures
