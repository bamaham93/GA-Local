# GA-Local: Shed Inventory Management System

![Python](https://img.shields.io/badge/python-3.14-blue)
![Django](https://img.shields.io/badge/django-5.1.2-success)

[//]: # (![Build]&#40;https://img.shields.io/github/actions/workflow/status/bamaham93/GA-Local/django.yml?branch=main&#41;)
[//]: # (![Coverage]&#40;https://img.shields.io/badge/coverage-in_progress-yellow&#41;)
[![CI](https://github.com/bamaham93/GA-Local/actions/workflows/ci.yml/badge.svg)](https://github.com/bamaham93/GA-Local/actions/workflows/ci.yml)

**GA-Local** is a Django web app built to manage custom shed inventory for Green Acres Outdoor Living. It provides internal tools for tracking, reviewing, and reporting on sheds from initial wishlisting to final delivery.

---

## 🔧 Features

- 🚚 **Inventory Lifecycle Management**  
  Track sheds through stages: `Wishlist` → `To Order` → `Ordered` → `Inventory` → `Sold`

- ✅ **Two-Step Review System**  
  Built-in reviewer tracking to ensure accuracy with time-stamped review logs and initials printed on the buildsheet PDF

- 📄 **Custom Buildsheet Generation**  
  Automatically overlays shed details on a builder-ready PDF using ReportLab

- 🔍 **Web vs Inventory Reconciliation**  
  Compare live website data to internal records with sortable card views and tabbed interface

- 📬 **Email Automation**  
  Automatically notify the marketing team when a shed is sold *(toggle coming soon)*

- 🧾 **Reports App**  
  HTML and (soon) PDF reports for sold sheds over custom timeframes

- 📦 **Clearance Shed Matching**  
  Matches clearance listings on the website to inventory records using serial numbers

---

## 📁 Project Structure

greenacres/
│
├── inventory/ # Main shed tracking logic, models, views, PDF rendering
├── webtools/ # Scraper interface, web vs inventory tools
├── reports/ # Sold sheds reporting system
├── templates/ # Shared HTML templates with modern Bootstrap styling
├── static/ # CSS, JS, images
├── manage.py # Django entry point
└── requirements.txt # Project dependencies


---

## 🚀 Getting Started

1. Clone the repo:
   ```bash
   git clone https://github.com/bamaham93/GA-Local.git
   cd GA-Local
2. Set up your environment:

python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
3. Apply migrations and run:
python manage.py migrate
python manage.py runserver
4. Log into the admin:
python manage.py createsuperuser

## 🧪 Testing
Unit tests cover comparison logic and data matching:
python manage.py test

## 🛡 Review Logging
Each shed is reviewed by two different users before being finalized. This helps eliminate mistakes and ensures clarity in build and delivery instructions.


## 🧠 Future Roadmap
* Status change logging 
* Vinyl buildsheet support 
* Clearance shed scraping 
* Two-step buildsheet review 
* PDF report generation for sold sheds 
* Marketing email toggle for sold sheds 
* Drag-and-drop layout editor for buildsheet 
* Option model integration 
* Dark mode support 
* DTO and log support in scraping pipeline

## 📦 Backup & Caching
* Uses Django’s caching system to prevent excessive scraping during high traffic 
* Supports periodic SQLite backups (see docs/backup.md, coming soon)

Let me know if you’d like to add badges, deployment info, or contributor notes!

## Note about `manage.py`

The canonical Django entrypoint lives at `greenacres/manage.py`. A tiny wrapper at the repository root
forwards to `greenacres.manage` so commands like `python manage.py test` also work from the repo root.

Recommendations:
- Edit `greenacres/manage.py` (the canonical file) when changing management behaviour.
- In automation prefer `python -m greenacres.manage <command>` to avoid ambiguity.
