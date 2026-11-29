# EduMotion AI — Database Schema

**Engine:** PostgreSQL 16  
**ORM:** SQLAlchemy 2.0 (async via asyncpg)  
**Migrations:** Alembic  

---

## Entity Relationship Diagram

```
┌──────────────────┐
│      users       │
├──────────────────┤       1
│ id  (PK, UUID)   │───────┐
│ email  (unique)  │       │
│ username (unique)│       │  owns
│ hashed_password  │       │
│ full_name        │       │
│ is_active        │       │
│ created_at       │       │
│ updated_at       │       ▼  *
└──────────────────┘  ┌──────────────────┐
                      │     projects     │
                      ├──────────────────┤       1
                      │ id  (PK, UUID)   │───────┬───────┬──────┬──────┐
                      │ owner_id  (FK)   │       │       │      │      │
                      │ title            │       │       │      │      │
                      │ description      │       │       │      │      │
                      │ status           │       │       │      │      │
                      │ audio_filename   │       │       │      │      │
                      │ audio_duration_s │       │       │      │      │
                      │ audio_codec      │       │       │      │      │
                      │ audio_sample_rate│       │       │      │      │
                      │ error_message    │       │       │      │      │
                      │ output_filename  │       │       │      │      │
                      │ output_duration_s│       │       │      │      │
                      │ created_at       │       │       │      │      │
                      │ updated_at       │       │       │      │      │
                      │ completed_at     │       │       │      │      │
                      └──────────────────┘       │       │      │      │
                                                 │       │      │      │
                     *                     *     │   1   │  *   │  *   │
              ┌────────────────┐  ┌────────────┐ │ ┌─────┴────┐ │ ┌───┴──────────┐
              │ project_       │  │ transcripts│ │ │storyboard│ │ │ render_jobs   │
              │ documents      │  ├────────────┤ │ │    s     │ │ ├──────────────┤
              ├────────────────┤  │ id  (PK)   │ │ ├──────────┤ │ │ id  (PK)     │
              │ id  (PK)       │  │ project_id │ │ │ id (PK)  │ │ │ project_id   │
              │ project_id(FK) │  │   (FK,uniq)│ │ │project_id│ │ │ celery_task_id│
              │ filename       │  │ full_text  │ │ │ (FK,uniq)│ │ │ status       │
              │ file_type      │  │ language   │ │ │ version  │ │ │ stage        │
              │ file_size_bytes│  │ segments   │ │ │main_topic│ │ │ attempt      │
              │ extracted_text │  │   (JSON)   │ │ │ scenes   │ │ │ error_message│
              │ extracted_     │  │ provider   │ │ │  (JSON)  │ │ │ started_at   │
              │   metadata     │  │ created_at │ │ │raw_ai_   │ │ │ completed_at │
              │   (JSON)       │  │ updated_at │ │ │ response │ │ │ created_at   │
              │ created_at     │  └────────────┘ │ │created_at│ │ └──────────────┘
              └────────────────┘                 │ │updated_at│ │
                                                 │ └──────────┘ │
                                                 │          *   │
                                                 │  ┌───────────┴──┐
                                                 │  │project_assets│
                                                 │  ├──────────────┤
                                                 │  │ id  (PK)     │
                                                 └──│ project_id   │
                                                    │ asset_type   │
                                                    │ relative_path│
                                                    │ created_at   │
                                                    └──────────────┘
```

---

## Tables

### users
| Column | Type | Constraints |
|--------|------|-------------|
| id | UUID (string) | PK |
| email | VARCHAR(255) | NOT NULL, UNIQUE, indexed |
| username | VARCHAR(100) | NOT NULL, UNIQUE, indexed |
| hashed_password | VARCHAR(255) | NOT NULL |
| full_name | VARCHAR(255) | nullable |
| is_active | BOOLEAN | NOT NULL, default true |
| created_at | DATETIME | NOT NULL, default now() |
| updated_at | DATETIME | NOT NULL, default now(), auto-update |

### projects
| Column | Type | Constraints |
|--------|------|-------------|
| id | UUID (string) | PK |
| owner_id | UUID (string) | FK→users.id, NOT NULL, indexed, CASCADE |
| title | VARCHAR(500) | NOT NULL |
| description | TEXT | nullable |
| status | VARCHAR(50) | NOT NULL, default 'pending', indexed |
| audio_filename | VARCHAR(500) | nullable |
| audio_duration_seconds | FLOAT | nullable |
| audio_codec | VARCHAR(100) | nullable |
| audio_sample_rate | INTEGER | nullable |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |
| completed_at | DATETIME | nullable |
| error_message | TEXT | nullable |
| output_filename | VARCHAR(500) | nullable |
| output_duration_seconds | FLOAT | nullable |

### project_documents
| Column | Type | Constraints |
|--------|------|-------------|
| id | UUID | PK |
| project_id | UUID | FK→projects.id, NOT NULL, indexed, CASCADE |
| filename | VARCHAR(500) | NOT NULL |
| file_type | VARCHAR(50) | NOT NULL (pdf / pptx) |
| file_size_bytes | INTEGER | nullable |
| extracted_text | TEXT | nullable |
| extracted_metadata | JSON | nullable |
| created_at | DATETIME | NOT NULL |

### transcripts
| Column | Type | Constraints |
|--------|------|-------------|
| id | UUID | PK |
| project_id | UUID | FK→projects.id, NOT NULL, UNIQUE, CASCADE |
| full_text | TEXT | nullable |
| language | VARCHAR(50) | nullable |
| segments | JSON | nullable — `[{start, end, text, confidence}]` |
| provider | VARCHAR(100) | nullable |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

### storyboards
| Column | Type | Constraints |
|--------|------|-------------|
| id | UUID | PK |
| project_id | UUID | FK→projects.id, NOT NULL, UNIQUE, CASCADE |
| version | INTEGER | NOT NULL, default 1 |
| main_topic | VARCHAR(500) | nullable |
| scenes | JSON | nullable — validated scene array |
| raw_ai_response | TEXT | nullable |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

### render_jobs
| Column | Type | Constraints |
|--------|------|-------------|
| id | UUID | PK |
| project_id | UUID | FK→projects.id, NOT NULL, indexed, CASCADE |
| celery_task_id | VARCHAR(255) | nullable, indexed |
| status | VARCHAR(50) | NOT NULL, default 'queued' |
| stage | VARCHAR(100) | nullable |
| attempt | INTEGER | NOT NULL, default 1 |
| error_message | TEXT | nullable |
| started_at | DATETIME | nullable |
| completed_at | DATETIME | nullable |
| created_at | DATETIME | NOT NULL |

### project_assets
| Column | Type | Constraints |
|--------|------|-------------|
| id | UUID | PK |
| project_id | UUID | FK→projects.id, NOT NULL, indexed, CASCADE |
| asset_type | VARCHAR(100) | NOT NULL |
| relative_path | VARCHAR(1000) | NOT NULL |
| created_at | DATETIME | NOT NULL |

---

## Cascade Rules

All child tables use `ON DELETE CASCADE` from `projects`. Deleting a project removes all associated documents, transcripts, storyboards, render jobs, and asset records.

Deleting a user cascades to their projects, which cascades to all children.

---

## Migration

```bash
cd backend
alembic upgrade head       # apply all migrations
alembic downgrade -1       # roll back one step
alembic revision --autogenerate -m "description"  # auto-detect changes
```
