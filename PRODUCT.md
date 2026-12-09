# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

University students submit course work and read released grades. Instructors publish assignments, review grading proposals, and decide what to release. Both roles have equal priority in the dashboard.

## Product Purpose

Rubrica supports rubric-based grading in university courses. Students can find assignments, read released feedback, ask questions about course material, and appeal a grade. Instructors can publish assignments and resolve grading and appeal work in their courses.

## Capabilities and Constraints

- Grading agents propose scores and feedback. Instructors approve every grade before a separate release service publishes it.
- The API controls role and course access. The frontend uses the existing routes and browser content security policy.
- Use only synthetic data in development and demonstrations. The reference screenshots inform layout and contain no Rubrica course content.

## Product Principles

- Make the interface self-explanatory through clear labels, hierarchy, and control states. Use supporting copy only for information users need to act, such as field requirements, errors, or the consequences of a decision.

## Evidence on Hand

The product workflow is documented in `README.md`, `01-interfaces.md`, and `docs/demo-script.md`. The frontend mock API supplies synthetic users, courses, assignments, and grades for local review.
