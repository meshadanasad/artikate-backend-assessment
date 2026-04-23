# Artikate Studio Backend Assessment

## Quick Start (under 5 minutes)

### Prerequisites
- Python 3.11+
- Redis server running on localhost:6379
- Git

### Setup

```bash
# 1. Clone and enter directory
git clone <your-repo-url> artikate-assessment
cd artikate-assessment

# 2. Create virtual environment
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt
pip install fakeredis  # for tests only

# 4. Apply migrations
python manage.py migrate

# 5. Run all tests
python manage.py test
# OR with pytest:
pytest
```

### Running the Development Server
```bash
python manage.py runserver
```

### Running Celery Worker (Section 2)
```bash
# Terminal 1: Redis (if not running)
redis-server

# Terminal 2: Celery worker
celery -A config worker -l info
```

### Environment Variables
```
REDIS_URL=redis://localhost:6379/0  # default
DJANGO_SETTINGS_MODULE=config.settings  # default
```

## Project Structure
```
artiakte-assessment/
  config/               # Django project config, Celery app
  section1_diagnose/    # S1: N+1 query diagnosis and fix
  section2_jobqueue/    # S2: Rate-limited async job queue
  section3_multitenant/ # S3: Multi-tenant data isolation
  DESIGN.md             # Architecture decisions for S2
  ANSWERS.md            # Written answers for all sections
  README.md
  requirements.txt
```

## Sections
- **Section 1**: `python manage.py test section1_diagnose`
- **Section 2**: `python manage.py test section2_jobqueue`
- **Section 3**: `python manage.py test section3_multitenant`
- **Section 4**: See ANSWERS.md

## django-silk Profiling
1. Start the dev server
2. Visit `/s1/broken/` and `/s1/fixed/`
3. View profiling at `/silk/`
