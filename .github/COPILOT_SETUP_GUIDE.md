# Copilot Setup Guide for GA-Local

This document provides maintainers with recommendations and best practices for using GitHub Copilot coding agent effectively in the GA-Local repository.

## 📝 What Was Done

The `.github/copilot-instructions.md` file has been comprehensively enhanced with:

1. **Task Selection Guidelines** - Clear guidance on which tasks are good/bad for Copilot
2. **Security and Safety** - Restricted file modifications and security best practices
3. **Developer Workflows** - Step-by-step commands for Windows and macOS/Linux
4. **Testing Requirements** - Mandatory testing rules and expectations
5. **Code Patterns** - Repository-specific conventions to follow
6. **Troubleshooting** - Common issues and their solutions
7. **CI/CD Integration** - How Copilot interacts with GitHub Actions
8. **Communication Guidelines** - How to write good issues and iterate with Copilot
9. **Quick Reference Examples** - Concrete code examples following project patterns

## 🎯 Recommendations for Maintainers

### 1. Start Small and Build Trust

Begin by assigning Copilot simple, well-defined tasks:

**Good starter tasks:**
- Adding unit tests to untested functions
- Fixing flake8 or formatting issues
- Improving docstrings and code documentation
- Simple bug fixes with clear reproduction steps

**Example issue:**
```markdown
Title: Add tests for Shed.get_full_serial_number() method

Description:
Add comprehensive unit tests for the `get_full_serial_number()` method in 
`greenacres/inventory/models.py`.

Test cases should cover:
- Standard serial number format
- Edge cases (None, empty string, special characters)
- Consistency with database values

Acceptance criteria:
- Tests follow patterns in inventory/tests/test_models.py
- All tests pass with `python -m pytest -q`
- Coverage improves for the Shed model
```

### 2. Review Process

Establish a clear review workflow:

1. **Copilot creates a PR** automatically when assigned to an issue
2. **Automated checks run** (CI, linting, tests)
3. **Human review required** before merge
4. **Iterate with comments** - Use `@copilot` in PR comments to request changes
5. **Test locally** before approving - Don't rely solely on CI

### 3. Issue Template for Copilot Tasks

Consider creating an issue template specifically for Copilot:

```markdown
---
name: Copilot Task
about: Task suitable for GitHub Copilot coding agent
labels: copilot, ai-assisted
---

## Task Description
[Clear description of what needs to be done]

## Files to Modify
- [ ] `path/to/file1.py`
- [ ] `path/to/file2.py`

## Acceptance Criteria
- [ ] Tests pass
- [ ] Code follows repository patterns
- [ ] Documentation updated if needed

## Context
[Any additional context Copilot needs to know]

/cc @copilot
```

### 4. Monitor and Learn

Track Copilot's performance over time:

- **Success rate** - What percentage of PRs are accepted with minimal changes?
- **Time savings** - How much faster are tasks completed?
- **Quality issues** - What types of mistakes does Copilot make?
- **Patterns** - Which types of tasks work best?

### 5. Gradually Increase Complexity

As confidence builds, assign more complex tasks:

**Phase 1** (Current):
- Unit tests
- Formatting fixes
- Documentation

**Phase 2** (After 5-10 successful PRs):
- Simple bug fixes
- Adding form fields
- Template updates

**Phase 3** (After 20+ successful PRs):
- Feature additions following existing patterns
- Refactoring for maintainability
- Integration test additions

### 6. Things to Always Review Carefully

Even with trusted Copilot performance, always carefully review:

- Database migrations
- Security-related code (auth, permissions)
- External API integrations
- Configuration changes
- Dependency updates

## 🔒 Security Considerations

### Access Control

- Ensure Copilot only has access to non-sensitive repositories
- Review permissions in GitHub organization settings
- Audit Copilot's activity periodically

### Secrets Management

- Never allow Copilot to commit secrets or credentials
- Use GitHub Secrets for sensitive configuration
- Implement pre-commit hooks to catch accidental secret commits

### Code Review

- All Copilot PRs must have human approval
- Enable branch protection rules on `main`
- Require passing status checks before merge

## 📊 Measuring Success

### Key Metrics to Track

1. **Cycle Time** - Time from issue creation to PR merge
2. **Review Iterations** - Number of change requests per PR
3. **Test Pass Rate** - Percentage of PRs passing CI on first try
4. **Rollback Rate** - How often changes need to be reverted

### Expected Improvements

With well-defined tasks, you should see:

- **50-70% reduction** in time for routine tasks (tests, formatting, docs)
- **90%+ test pass rate** on CI for well-specified issues
- **1-2 review iterations** average for simple tasks
- **Near-zero rollback rate** for changes that passed review

## 🤝 Best Practices for Writing Copilot-Friendly Issues

### ✅ Do This

```markdown
Title: Add input validation to shed serial number field

Description:
Add validation to the Shed model's serial_number field to ensure:
- Only alphanumeric characters and hyphens allowed
- Minimum length of 5 characters
- Maximum length of 50 characters

Files to modify:
- greenacres/inventory/models.py (add validator)
- greenacres/inventory/tests/test_models.py (add test cases)

Acceptance criteria:
- Form validation prevents invalid serial numbers
- Unit tests cover valid and invalid cases
- Error messages are user-friendly
- Existing functionality is not broken
```

### ❌ Avoid This

```markdown
Title: Fix inventory

Description:
The inventory isn't working. Make it better.
```

### Key Elements of Good Issues

1. **Specific scope** - Clear boundaries on what to change
2. **Acceptance criteria** - Measurable definition of done
3. **File paths** - Exact locations to modify
4. **Examples** - Show desired behavior/output
5. **Context** - Any background knowledge needed

## 🔧 Troubleshooting

### Copilot Isn't Picking Up Issues

- Check that issues are properly labeled or assigned to @copilot
- Verify Copilot has repository access
- Ensure issue description is clear and actionable

### Copilot PRs Fail CI

- Review Copilot instructions for accuracy
- Ensure CI configuration is documented in instructions
- Check if pre-commit hooks are blocking changes

### Copilot Makes Wrong Assumptions

- Add more context to issue descriptions
- Reference specific files and patterns to follow
- Update copilot-instructions.md with clearer guidance

## 📚 Additional Resources

### GitHub Documentation

- [Best practices for using Copilot to work on tasks](https://docs.github.com/en/copilot/tutorials/coding-agent/get-the-best-results)
- [Piloting GitHub Copilot coding agent](https://docs.github.com/en/copilot/tutorials/coding-agent/pilot-coding-agent)
- [Managing access to Copilot coding agent](https://docs.github.com/en/copilot/concepts/agents/coding-agent/access-management)

### GitHub Blog Posts

- [GitHub Copilot coding agent 101](https://github.blog/ai-and-ml/github-copilot/github-copilot-coding-agent-101-getting-started-with-agentic-workflows-on-github/)
- [From idea to PR: Agentic workflows](https://github.blog/ai-and-ml/github-copilot/from-idea-to-pr-a-guide-to-github-copilots-agentic-workflows/)

### Repository-Specific

- `.github/copilot-instructions.md` - Instructions for Copilot agents
- `CONTRIBUTING.md` - General contribution guidelines
- `README.md` - Project overview and setup

## 🎓 Training Team Members

### Onboarding Checklist

- [ ] Read this setup guide
- [ ] Review `.github/copilot-instructions.md`
- [ ] Understand the PR review process
- [ ] Practice with 1-2 simple issues
- [ ] Learn to iterate with Copilot via PR comments
- [ ] Know when to escalate to human developers

### Skills Development

Team members should learn to:

1. **Write clear issues** - Practice crafting Copilot-friendly descriptions
2. **Review AI code** - Understand what to look for in Copilot PRs
3. **Iterate effectively** - Use PR comments to guide improvements
4. **Recognize limits** - Know when Copilot isn't the right tool

## ✅ Next Steps

1. **Pilot Period** - Run 10-20 simple tasks with Copilot
2. **Gather Feedback** - What worked well? What needs improvement?
3. **Refine Instructions** - Update copilot-instructions.md based on experience
4. **Expand Gradually** - Increase task complexity as confidence builds
5. **Document Learnings** - Keep this guide updated with new insights

---

**Last Updated**: 2026-01-25

**Maintainer Contact**: See CONTRIBUTING.md for maintainer information
