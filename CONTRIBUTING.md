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

**Critical**: All database schema changes MUST be made through Django's migration system.

### Making Schema Changes
1. Modify the model in Django code (e.g., `models.py`)
2. Create migration: `python manage.py makemigrations`
3. Review the generated migration file
4. Test locally: `python manage.py migrate`
5. Commit the migration file to git
6. Other developers/environments sync by running `python manage.py migrate`

### What NOT to Do
- ❌ Never manually modify database schema with SQL or database tools
- ❌ Never skip or selectively apply migrations between environments
- ❌ Never modify migration files after they've been applied

See `MIGRATION_NOTES.md` for detailed guidelines and examples.

---

Thank you for helping us maintain and improve `GA-Local` while prioritizing stability, reliability, and security. For any questions regarding AI contributions, please reach out to the repository maintainers.
