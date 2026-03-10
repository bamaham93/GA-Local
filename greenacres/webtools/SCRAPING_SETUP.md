# Web Scraping Scheduled Jobs

This document explains how to set up and use the scheduled web scraping jobs for updating website listings and sending weekly inventory reports.

## Overview

This project includes two management commands for web scraping:

1. **`update_website_listings`** - Scrapes website and updates cache (daily)
2. **`send_listings_report`** - Sends weekly email report with inventory discrepancies (Sundays)

The scraping operation is decoupled from HTTP request handling, keeping the web interface fast and responsive.

## Management Commands

### 1. update_website_listings

Scrapes the Green Acres website for current shed listings (both standard and clearance) and stores the results in Django's cache.

**Basic Usage:**
```bash
python manage.py update_website_listings
```

**With Custom Timeout:**
```bash
python manage.py update_website_listings --timeout 86400
```

This sets a 24-hour cache timeout (86400 seconds).

### 2. send_listings_report

Sends a weekly email report to marketing with sheds that are:
- Only on the website (not in inventory)
- Only in inventory (not on website)

**Basic Usage:**
```bash
python manage.py send_listings_report
```

By default, this only sends email on Sundays. To force sending on any day:

```bash
python manage.py send_listings_report --force
```

## Recommended Schedule

### Production Schedule (Cron)

Add to your crontab (`crontab -e`):

```cron
# Update website listings cache daily at 2 AM
0 2 * * * cd /path/to/GA-Local && /path/to/venv/bin/python greenacres/manage.py update_website_listings --timeout 86400 >> /var/log/ga-local/scraping.log 2>&1

# Send weekly inventory report every Sunday at 2:05 AM
5 2 * * 0 cd /path/to/GA-Local && /path/to/venv/bin/python greenacres/manage.py send_listings_report >> /var/log/ga-local/email-report.log 2>&1
```

**Why this schedule?**
- **2 AM**: After business hours, low server load
- **Daily cache update**: Keeps data fresh without hammering the website
- **Sunday reports**: Provides a stable weekly snapshot for review
- **5-minute offset**: Ensures cache is updated before email is sent

### Option 2: Systemd Timer (Linux)

**For Cache Updates:**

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
ExecStart=/path/to/venv/bin/python greenacres/manage.py update_website_listings --timeout 86400
StandardOutput=journal
StandardError=journal
```

Create `/etc/systemd/system/ga-local-scraper.timer`:

```ini
[Unit]
Description=Run GA-Local scraper daily at 2 AM
Requires=ga-local-scraper.service

[Timer]
OnCalendar=daily
OnCalendar=*-*-* 02:00:00
Unit=ga-local-scraper.service

[Install]
WantedBy=timers.target
```

**For Weekly Email Reports:**

Create `/etc/systemd/system/ga-local-report.service`:

```ini
[Unit]
Description=GA-Local Weekly Listings Report
After=network.target

[Service]
Type=oneshot
User=www-data
WorkingDirectory=/path/to/GA-Local
Environment="DJANGO_SETTINGS_MODULE=greenacres.settings"
ExecStart=/path/to/venv/bin/python greenacres/manage.py send_listings_report
StandardOutput=journal
StandardError=journal
```

Create `/etc/systemd/system/ga-local-report.timer`:

```ini
[Unit]
Description=Run GA-Local report every Sunday at 2:05 AM
Requires=ga-local-report.service

[Timer]
OnCalendar=Sun *-*-* 02:05:00
Unit=ga-local-report.service

[Install]
WantedBy=timers.target
```

Enable and start:

```bash
sudo systemctl enable ga-local-scraper.timer ga-local-report.timer
sudo systemctl start ga-local-scraper.timer ga-local-report.timer
sudo systemctl status ga-local-scraper.timer ga-local-report.timer
```

### Option 3: Windows Task Scheduler

**For Daily Cache Updates:**

1. Open Task Scheduler
2. Create Basic Task: "GA-Local Daily Scraper"
3. Trigger: Daily at 2:00 AM
4. Action: Start a program
   - Program: `C:\path\to\venv\Scripts\python.exe`
   - Arguments: `greenacres\manage.py update_website_listings --timeout 86400`
   - Start in: `C:\path\to\GA-Local`

**For Weekly Email Reports:**

1. Open Task Scheduler
2. Create Basic Task: "GA-Local Weekly Report"
3. Trigger: Weekly on Sunday at 2:05 AM
4. Action: Start a program
   - Program: `C:\path\to\venv\Scripts\python.exe`
   - Arguments: `greenacres\manage.py send_listings_report`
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

- **Cache Updates**: Daily at 2 AM
- **Email Reports**: Weekly on Sunday at 2:05 AM
- **Cache Timeout**: 24 hours (86400 seconds)
- **Rationale**: 
  - Daily updates keep data fresh without excessive scraping
  - Sunday reports provide a stable weekly snapshot for business review
  - After-hours scheduling avoids impacting business operations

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

### Test Email Command

Force send an email report on any day:
```bash
python manage.py send_listings_report --force
```

This is useful for testing the email functionality before scheduling.

### View Logs

The commands log to Django's logger. Check your log files or system journal:

```bash
# If using systemd
journalctl -u ga-local-scraper.service -f
journalctl -u ga-local-report.service -f

# If using cron
tail -f /var/log/ga-local/scraping.log
tail -f /var/log/ga-local/email-report.log
```

### Email Recipients

Email reports are sent to the address configured in `SHED_NOTIFICATION_EMAIL` setting (default: `marietta-stock-sheds@greenacres.info`). This is the same recipient as the sold shed notifications.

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
