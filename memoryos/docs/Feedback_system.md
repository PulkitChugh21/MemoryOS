# MemoryOS — Feedback & Issue Reporting System

I want to introduce a Feedback & Issue Reporting System into MemoryOS. This feature should be incorporated into my existing five-phase development roadmap, with each task assigned to the appropriate phase.

**IMPORTANT: Phase 2 is already fully completed. Do not reopen, rewrite, or unnecessarily modify any completed phase.**

Before making any changes, inspect the existing MemoryOS repository, project documentation, development roadmap, frontend, backend, database configuration, authentication system, and current integrations. Understand the existing architecture and follow its established conventions.

Do not assume that the architecture described below is already implemented exactly as specified. Verify the actual implementation first and adapt the feature accordingly.

The objective is to create a simple, reliable and secure feedback mechanism through which MemoryOS users can report bugs, suggest features, share UI/UX improvements, or provide general feedback. Every valid submission should be stored in Supabase and trigger an email notification to the project owner.

---

# PART 1 — DEVELOPMENT PHASE ALLOCATION

Add this feature to the existing roadmap using the following allocation.

## Phase 1 — Frontend

- Do not reopen or modify completed Phase 1 work unnecessarily.
- The feedback interface will be introduced as part of the later feedback-system integration.
- Reuse existing UI components, design tokens, styling conventions and modal patterns wherever possible.

## Phase 2 — Backend

**STATUS: COMPLETED.**

- Do not restart Phase 2.
- Do not rewrite existing backend functionality.
- Do not change existing authentication, API architecture or database connections unnecessarily.
- During Phase 3, add only the new feedback-specific backend functionality required for this feature.
- Reuse existing dependencies, authentication mechanisms, validation patterns and error-handling conventions.

## Phase 3 — Database and Email

This phase should contain the primary implementation of the feedback system.

### 3.1 Database implementation using Supabase

MemoryOS uses Supabase to manage its PostgreSQL database.

Create a dedicated `feedback` table with the following suggested fields:

| Field | Description |
|---|---|
| id | Unique feedback identifier |
| user_id | Authenticated user's ID, nullable for unauthenticated users |
| email | Submitter's email address |
| feedback_type | Bug, Feature Request, UI/UX Suggestion, General Feedback or Other |
| subject | Short description of the feedback |
| description | Detailed feedback message |
| source_page | Login Page, Projects Page or another supported source |
| project_id | Associated project ID, nullable |
| created_at | Automatic submission timestamp |
| status | New, In Progress or Resolved |
| notification_status | Email notification status, such as Pending, Sent or Failed |

Use appropriate PostgreSQL data types, constraints, indexes and default values.

Important requirements:

- Generate unique IDs for submissions.
- Automatically generate timestamps.
- Set new submissions to `New`.
- Support nullable user IDs and project IDs.
- Preserve feedback records even if email notifications fail.
- Do not expose database credentials or Supabase service-role keys in frontend code.
- Configure appropriate Supabase Row Level Security (RLS) policies.
- Public users must not be able to read or modify other people's feedback.
- Authenticated users must not be able to access administrative feedback records.
- Only authorized backend/admin operations should be able to access all submissions.

If a migration system already exists, use it rather than making undocumented manual schema changes.

Document any required Supabase SQL migration and setup instructions.

### 3.2 Backend API implementation

Create a dedicated feedback submission endpoint:

`POST /api/feedback`

Follow the existing API naming conventions if the project uses a different route structure.

Use Pydantic schemas for request validation.

The endpoint should accept:

- Email address
- Feedback type
- Subject
- Description
- Source page
- Optional project ID
- User ID derived from the authenticated session when available

Do not trust a user ID supplied by the frontend. Derive it from the verified authentication context.

The endpoint should:

1. Receive the feedback submission.
2. Validate all required fields.
3. Validate the email format.
4. Sanitize and validate user-provided input.
5. Apply rate limiting and spam protection.
6. Save the submission in Supabase.
7. Trigger an email notification.
8. Return a clear response to the frontend.

Use the existing backend architecture and dependencies.

Do not duplicate database connection logic or introduce an unnecessary second backend.

### 3.3 Email integration

Use Resend as the preferred email delivery service unless an existing email provider is already configured and suitable.

Documentation: https://resend.com/docs

Configure the integration through backend environment variables.

Never expose the Resend API key in frontend code.

The email should be sent to the project owner's configured email address.

The sender should be a verified email/domain configured with the email provider.

Set the submitter's email address as the `Reply-To` address so that the project owner can directly reply to the user from the notification email.

The notification email should include:

- Feedback ID
- Feedback type
- Submitter's email
- Subject
- Description
- Source page
- Associated project name or ID, if applicable
- Submission timestamp

Use a clean, readable email template consistent with MemoryOS branding.

Suggested email subject:

`[MemoryOS] New Feedback — {Feedback Type}: {Subject}`

### 3.4 Email delivery failure handling

This is particularly important.

Database persistence and email delivery must be treated as separate operations.

If the database insertion succeeds but email delivery fails:

- Do not delete or roll back the saved feedback.
- Mark the notification status as `Failed`.
- Log the failure securely.
- Return a response indicating that the feedback has been saved, but the notification could not be sent.
- Allow future notification retries through an appropriate backend mechanism.

If database insertion itself fails:

- Do not claim that the feedback was submitted.
- Return an appropriate error response.

The system must never silently lose a valid submission.

---

# PART 2 — FRONTEND FEEDBACK EXPERIENCE

Implement the actual feedback interface during Phase 3, integrating it with the existing frontend.

The design should be consistent with the existing MemoryOS UI. Do not introduce an unrelated visual design or change the existing login or projects page layout unnecessarily.

## 2.1 Placement

Provide the same reusable feedback modal in two locations.

**A. Login page**

Add a small `Contact / Feedback` option below the login form or in the existing footer area.

Purpose:
- Login problems.
- Registration issues.
- General questions.
- Suggestions.

This option must be accessible without requiring authentication.

**B. Projects page**

Add a `Share Feedback` button in an appropriate location, preferably near the page heading or existing navigation.

Purpose:
- Project-related bugs.
- Feature requests.
- UI/UX improvements.
- General application feedback.

If the user reports an issue from an individual project context, automatically attach its project ID and name.

Do not force users to manually enter information already available from the application.

## 2.2 Feedback form design

Create a reusable modal/dialog with the following fields.

**1. Feedback Type**

Dropdown options:

- Bug / Technical Issue
- Feature Request
- UI / UX Suggestion
- General Feedback
- Other

**2. Email Address**

- Required.
- Validate email format.
- If the user is authenticated and a verified email is available, prefill it.
- Allow the user to correct it if appropriate.
- For unauthenticated visitors, require manual entry.

**3. Subject**

- Required.
- Short and meaningful.
- Apply reasonable length restrictions.

**4. Description**

- Required.
- Multiline text field.
- Provide a helpful placeholder explaining that users should describe their issue or suggestion.
- Apply reasonable minimum and maximum length restrictions.

Keep the form simple. Do not add unnecessary mandatory fields.

## 2.3 Automatically captured contextual information

Attach the following information automatically where available:

- Source page: Login Page / Projects Page.
- Project ID and project name, if applicable.
- Authenticated user ID, if applicable.
- Submission timestamp.

These should be backend-managed or derived from trusted application context wherever possible, rather than blindly trusting frontend values.

Do not display unnecessary technical metadata to users.

## 2.4 Submission states and user messages

The feedback form must provide clear visual feedback throughout the submission process.

Implement the following states:

**A. Idle state**

The form is displayed normally and the Submit button is enabled when the required fields are valid.

**B. Submitting state**

When the user clicks Submit:

- Disable the Submit button to prevent duplicate submissions.
- Show a loading indicator.
- Display a message such as `Submitting your feedback...`.
- Prevent accidental repeated requests.

**C. Successful submission**

If the feedback is successfully saved and the email notification is successfully sent, display:

Title: `Thank you for your feedback!`

Message:

`Your feedback has been successfully submitted. We appreciate you taking the time to help improve MemoryOS.`

Show a success icon and provide an option to close the modal.

**D. Database submission successful, email notification failed**

Do not show a complete submission failure.

Display:

Title: `Your feedback has been received!`

Message:

`Your feedback has been safely saved, but we couldn't send the notification email at the moment. Your submission is still recorded. Thank you for helping us improve MemoryOS.`

This distinction is essential because the feedback is already stored.

**E. Submission failure**

If the backend or database fails to save the feedback, display:

Title: `Unable to submit feedback`

Message:

`Something went wrong while submitting your feedback. Please check your connection and try again.`

Provide a visible `Try Again` option.

Do not clear the user's entered information after a failed submission.

**F. Validation errors**

Display meaningful errors next to the relevant fields.

Examples:

- `Please enter a valid email address.`
- `Subject is required.`
- `Please describe your feedback.`
- `Your description exceeds the allowed length.`

**G. Network or server errors**

Handle:

- Network connection failures.
- Request timeouts.
- Server errors.
- Authentication errors, where applicable.
- Rate-limit responses.
- Unexpected API responses.

Display understandable messages instead of exposing raw backend exceptions, stack traces or internal technical details.

The UI should never remain stuck in a loading state after a request fails.

---

# PART 3 — PHASE 4: TESTING AND VALIDATION

Add the complete feedback-system testing plan to Phase 4.

Test the entire workflow, not just the appearance of the modal.

## 3.1 Frontend testing

Test:

- Feedback button visibility on both pages.
- Modal opening and closing.
- Form validation.
- Dropdown selection.
- Email validation.
- Required-field validation.
- Loading state.
- Success state.
- Database failure state.
- Email notification failure state.
- Retry functionality.
- Mobile and desktop responsiveness.

## 3.2 Backend testing

Test:

- Valid feedback submission.
- Invalid email addresses.
- Missing required fields.
- Excessively long inputs.
- Invalid project references.
- Unauthenticated submissions from the login page.
- Authenticated submissions from the projects page.
- Rate limiting.
- Spam protection.
- Unauthorized database access.
- Duplicate submission prevention where appropriate.

## 3.3 Email testing

Verify:

- Correct recipient.
- Correct email subject.
- Correct feedback details.
- Correct Reply-To address.
- Successful delivery.
- Proper handling of email-provider failures.
- Database record preservation when email delivery fails.

## 3.4 Database testing

Verify:

- Records are correctly inserted into Supabase.
- Timestamps are generated correctly.
- Status defaults to `New`.
- Notification status is updated correctly.
- Users cannot access other users' feedback.
- Administrative access is restricted appropriately.

## 3.5 External beta testing

Before completing Phase 5, make the feedback system available to a small group of external testers.

Ask them to use MemoryOS naturally and submit feedback if they encounter issues or have suggestions.

Use the collected feedback to identify recurring issues and prioritize improvements.

Do not mark the feature complete until its main submission, persistence, notification and error-handling flows have been tested.

---

# PART 4 — PHASE 5: FUTURE ENHANCEMENTS

Add the following as future enhancements, not mandatory requirements for the initial MVP.

## 4.1 Admin Feedback Dashboard

Create a dedicated admin-only feedback management section within MemoryOS.

Suggested features:

- View all feedback submissions.
- Search by subject, email or feedback ID.
- Filter by feedback type.
- Filter by submission date.
- Filter by source page.
- Filter by project.
- Filter by status.
- View complete feedback details.
- Change status between New, In Progress and Resolved.
- View submission timestamps.
- View email notification status.

Only authorized administrators should be able to access this dashboard.

Implement proper backend authorization and database policies. Hiding the dashboard link in the frontend is not sufficient security.

## 4.2 Feedback details view

When an administrator selects a submission, show:

- Feedback ID.
- Submitter email.
- Feedback type.
- Subject.
- Full description.
- Source page.
- Project information.
- Submission date.
- Current status.
- Email notification status.

Allow the administrator to update the feedback status.

## 4.3 Future improvements

Keep these as optional future enhancements:

- Screenshot attachments for bug reports.
- Internal notes for administrators.
- Feedback analytics.
- Identification of frequently reported issues.
- AI-assisted categorization and summarization of feedback.
- Email notification retry management.
- User-facing feedback reference IDs.

Do not implement these as part of the initial MVP unless they are already supported by the existing architecture and can be added without unnecessary complexity.

---

# PART 5 — SECURITY AND ENGINEERING REQUIREMENTS

Throughout implementation, follow these requirements:

1. Never expose Supabase service-role keys, database credentials or email-provider API keys in frontend code.
2. Use backend environment variables for secrets.
3. Apply Supabase RLS and appropriate authorization.
4. Validate all inputs on the backend, even if frontend validation exists.
5. Apply reasonable rate limits to public feedback submissions.
6. Implement a honeypot or equivalent lightweight bot-protection mechanism.
7. Do not trust frontend-supplied user IDs.
8. Avoid storing unnecessary personal information.
9. Never expose raw exceptions or stack traces to users.
10. Preserve existing MemoryOS authentication and functionality.
11. Follow the project's existing coding conventions and architecture.
12. Avoid introducing unnecessary dependencies.
13. Ensure that email failures never cause successfully saved feedback to be lost.
14. Keep database migrations and configuration changes documented.
15. Ensure that all new functionality is compatible with the existing deployment setup.

Do not implement file attachments in the initial MVP. Keep that for future enhancement.

---

# PART 6 — ROADMAP AND DOCUMENTATION UPDATES

This is an important instruction.

Update the existing MemoryOS development roadmap and relevant project documentation to include this feature in its appropriate phases.

Use the existing documentation files and formatting conventions. Do not create a duplicate roadmap if one already exists.

The roadmap should clearly show:

**Phase 2:** Completed — no reopening.

**Phase 3 — Database and Email:**
- Feedback database schema.
- Supabase integration.
- Feedback API endpoint.
- Reusable frontend feedback modal.
- Login page integration.
- Projects page integration.
- Email provider integration.
- Email notification handling.
- Success and error states.

**Phase 4 — Testing:**
- Frontend testing.
- Backend testing.
- Database testing.
- Email delivery testing.
- Security and authorization testing.
- External beta testing.
- Feedback-driven bug fixes.

**Phase 5 — Future Enhancement:**
- Admin feedback dashboard.
- Feedback filtering and search.
- Status management.
- Internal notes.
- Analytics and optional AI-assisted feedback analysis.

If the existing phase documentation has a different structure or naming convention, preserve that structure while incorporating these tasks.

Clearly distinguish between:
- Planned.
- In Progress.
- Completed.
- Future Enhancement.

Do not mark any new feature as completed simply because it has been added to the roadmap.

---

# PART 7 — EXECUTION INSTRUCTIONS

For now, your first responsibility is to inspect the current MemoryOS project and integrate this feature into the existing development plan.

Follow this sequence:

1. Inspect the complete existing project structure.
2. Identify the current roadmap and phase documentation.
3. Inspect the existing Supabase connection and database models.
4. Inspect the existing FastAPI backend and API structure.
5. Inspect authentication and user-context handling.
6. Inspect the frontend login and projects pages.
7. Identify existing email integrations, if any.
8. Map the new feedback feature to the appropriate phases.
9. Update the relevant roadmap and documentation.
10. Provide a clear implementation plan, including files likely to be modified, dependencies, configuration requirements and any required Supabase setup.

**Do not immediately start implementing every feature in this prompt.**

Since Phase 2 is completed, and Phase 3 is the next development phase, do not disturb existing completed work or begin Phase 4/5 enhancements prematurely.

Implement Phase 3 functionality only when it fits the current development workflow. Keep Phase 4 and Phase 5 tasks documented for their respective stages.

If any technical decision depends on missing configuration, unavailable credentials or an unclear existing implementation, identify it and explain what is required rather than guessing.

At the end of your inspection and planning:

- Summarize what you found in the existing architecture.
- Explain exactly what you added to each phase.
- List the documentation files updated.
- Identify any dependencies or environment variables required.
- Highlight any potential conflicts with existing functionality.
- State what should be implemented next.

The overall goal is to introduce a professional, secure and maintainable feedback system into MemoryOS without disrupting its existing development roadmap or functionality.