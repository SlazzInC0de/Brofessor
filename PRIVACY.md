# Privacy Policy

Last updated: 4 December 2026

This policy covers Brofessor as it exists in this repository. If you run your own copy, you are responsible for how your deployment handles data.

## What Brofessor processes

- **Topics and lesson settings** you enter (topic, level, length, language). These are sent to the backend to generate a lesson.
- **Uploaded material** (PDF, PPTX, TXT, MD), when uploads are turned on for the server. Its text and figures are extracted and used only to build your lessons.
- **Doubts** you type during a class, with the lesson they belong to. They are sent to the AI provider to answer you and are not stored on the server; the chat history lives only in your browser tab.
- **Your IP address**, held in memory by the backend for rate limiting (default: 20 lessons and 60 doubts per IP per hour). It is not written to disk.

Brofessor has no accounts and does not ask for your name, email or any other personal details.

## Third-party AI providers

To generate a lesson or answer a doubt, the backend sends your topic, settings, doubt and any extracted material to the configured LLM provider (Google Gemini or an OpenAI-compatible API, set by `BROFESSOR_PROVIDER`). That provider's own privacy policy applies to the data it receives. In `replay` mode nothing is sent to any provider.

Do not upload material that contains personal, confidential or sensitive information.

## What is stored

- **Lessons from a typed topic** are cached on the server as JSON (the lesson plus title, subject, topic, level, language, model and creation time) so the same topic can be replayed without calling the AI again. They appear in the public list of recent lessons (`/api/lessons`). Do not put anything private in a topic.
- **Uploaded material:** the original file is not saved. What is extracted from it is: the text of each page, the figures, and their traced outlines, plus the lessons and narration audio made from it. This is needed to generate lessons and answer doubts about it.
  - It is **never listed** publicly. It can be opened only with its id (a hash of the file, which nobody can guess without having the file), and lessons made from it only with their own id.
  - It is **deleted automatically after 7 days** (`BROFESSOR_RETENTION_DAYS`), together with every lesson and audio file made from it.
  - There are no accounts yet, so anyone who has a lesson's link can open it. Do not upload anything personal or confidential.
  - A public deployment should run with uploads turned off (`BROFESSOR_UPLOADS=off`) until per-user storage exists. The public demo does.
- **Narration audio** for lessons is cached by the hash of its text, with the lesson it belongs to.

## Cookies and tracking

Brofessor uses no cookies, analytics or advertising trackers.

## Removal requests

To have a cached lesson or uploaded material removed before it expires, email **vsuryansh080405@gmail.com** with the lesson title or link.

## Changes

Changes to this policy are made in this file and are visible in its commit history.
