# Contributing to GA-Local

Thank you for your interest in contributing to the `GA-Local` repository! This document outlines the rules and expectations for contributions, including those generated or assisted by AI, to ensure the stability, security, and reliability of this business-critical application.

---

## General Contribution Guidelines
- All contributions, whether by humans or AI, **must be reviewed and approved by a human maintainer** before being merged into the main branch.
- Contributors should adhere to the repository's coding standards and maintain consistency with the existing codebase.
- Ensure all changes are properly tested, documented, and justified.

## Rules for AI Interactions

### Code Standards and Scope
1. **Coding Style**: AI-generated code must conform to the repository's existing conventions, including naming standards, formatting, and modularity.
2. **Scope Limitations**: AI **must not make direct changes** to sensitive files such as:
   - `README.md`
   - `LICENSE`
   - Deployment scripts
   - Configuration files
3. **Manual Review Required**: AI-generated changes must be submitted as pull requests and explicitly flagged as AI-assisted.

---

### Testing and Validation
4. **Mandatory Testing**:
   - All AI-generated code must include thorough tests for new functionality.
   - Changes must pass all existing automated tests before review.
5. **Prohibited Changes**:
   - No AI-generated code should skip or weaken test coverage.
   - AI may suggest optimizations but must maintain backward compatibility.

---

### Data Safety

- **Never delete the database:** Under no circumstances should automated tools, AI agents, or maintainers delete or overwrite the project's production or development database files (for example, `db.sqlite3`) as part of routine testing, migrations, or automation steps. All database-modifying operations must be deliberate, documented, and reversible.
- **Safe testing guidance:** Tests must run against ephemeral test databases (Django's test runner creates and destroys these automatically). When running local migrations or maintenance scripts, developers should ensure they are operating against the correct environment and have backups or versioned copies before performing destructive operations.

Additions to CI or automation that could modify or remove databases must include explicit safeguards (confirmation flags, backups, run-once protections) and require human approval before execution.

---

### Feature Branches
**Use Feature Branches**
Use feature branches to prevent accidental deployment of experimental features into production. When the feature branch is created, also create a Pull Request to merge the feature branch back into main, so that it is ready when the feature is complete.

---

### Documentation
6. **Update Requirements**: AI-generated changes should update relevant documentation (e.g., usage guides, comments) to reflect modifications.
7. **Proposal Mode**: AI can assist in drafting new sections or improving clarity in documentation but requires explicit review and approval.

---

### Issue and Pull Request Management
8. **Restricted Autonomy**:
   - AI cannot independently resolve or close issues.
   - It may propose breaking down large issues into smaller tasks if requested.
9. **Flag as AI-Generated**:
   - Clearly label issues or pull requests involving AI with an `[AI-Generated]` tag.
   - Provide a detailed description explaining the intent and logic behind proposed changes.

---

### Ethical and Security Considerations
10. **Dependency Management**:
    - AI must not add, remove, or modify project dependencies without prior approval.
    - All dependency changes must be reviewed for licensing, security, and version compatibility.
11. **Security Compliance**:
    - AI must avoid introducing code that could compromise application security or user data.
    - Contributions must adhere to industry best practices for secure software development.

---

### Feedback and Accountability
12. **Feedback Loop**:
    - Any issues, bugs, or unexpected behavior stemming from AI-generated changes must be documented, reported, and prevented in future contributions.
13. **Iterative Improvement**:
    - These rules will be periodically revisited and refined based on experience working with AI.

---

## Database Migrations

**⚠️ CRITICAL**: All database schema changes MUST be made through Django's migration system. Never manually modify the database schema using SQL, database tools, or direct database access.

### Why This Matters

1. **Reproducibility**: Migrations ensure all environments (development, testing, production) have identical database schemas
2. **Version Control**: Migration files are tracked in git, providing a complete history of schema changes
3. **Rollback Safety**: Django migrations can be reversed if needed
4. **Team Synchronization**: Other developers can apply the same changes by running migrations
5. **Deployment Consistency**: Production deployments apply the same migrations that were tested in development

### Making Schema Changes

1. **Modify the model** in your Django code (e.g., `models.py`)
2. **Create a migration**:
   ```bash
   cd greenacres
   python manage.py makemigrations
   ```
3. **Review the migration file** that was created in `migrations/`
4. **Test the migration** locally:
   ```bash
   python manage.py migrate
   ```
5. **Commit the migration file** to git:
   ```bash
   git add inventory/migrations/XXXX_*.py
   git commit -m "Add migration for new field"
   ```
6. **Push to repository** so others can use it

### Applying Migrations

On any machine (dev, test, prod), simply run:
```bash
cd greenacres
python manage.py migrate
```

This ensures all environments stay synchronized.

### What NOT to Do

❌ **Never** manually create/modify database tables or columns using:
- SQL commands (`ALTER TABLE`, `CREATE TABLE`, etc.)
- Database GUI tools (pgAdmin, MySQL Workbench, DB Browser for SQLite)
- Direct database file modifications
- Custom scripts that bypass Django's migration system

❌ **Never** skip migrations or apply them selectively in production while applying different ones in development

❌ **Never** modify migration files after they've been applied to any environment

### Common Scenarios

#### Scenario: Need to add a new field
✅ **Correct**: Modify the model, run `makemigrations`, test, commit the migration file  
❌ **Wrong**: Add the column directly in the database

#### Scenario: Production database is missing a column
✅ **Correct**: Run `python manage.py migrate` to apply pending migrations  
❌ **Wrong**: Manually add the column with SQL

#### Scenario: Migration conflict or error
✅ **Correct**: Fix the migration file, test it, then apply it  
❌ **Wrong**: Apply part of the migration manually and skip the rest

### Checking Migration Status

To see which migrations have been applied:
```bash
python manage.py showmigrations
```

Applied migrations show `[X]`, pending ones show `[ ]`.

### Troubleshooting

If you encounter migration errors:

1. **Check which migrations are applied**: `python manage.py showmigrations`
2. **Never fix by manual SQL** - instead, create a new migration that handles the edge case
3. **For conflicting migrations**: Create a custom RunPython migration that checks state before modifying
4. **Document any special cases** in the migration file with comments

---

Thank you for helping us maintain and improve `GA-Local` while prioritizing stability, reliability, and security. For any questions regarding AI contributions, please reach out to the repository maintainers.
