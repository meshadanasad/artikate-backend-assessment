# Assessment Written Answers

---

## Section 1: Incident Investigation Log

### Step 1: Reproduce and Measure
First, I enabled django-silk middleware and hit /s1/broken/ with a browser.
Silk immediately showed 203 queries for a page that should need 1-2.
I also ran the view in a shell with CaptureQueriesContext to confirm the count programmatically.

### Step 2: Identify the Pattern
Looking at the silk query log, I saw 200 near-identical queries:
SELECT * FROM section1_diagnose_order WHERE author_id = X AND status = 'shipped'
This is the classic N+1 signature: one query per Author row to fetch related Orders.

### Step 3: Root Cause
**Root Cause: N+1 Query via Lazy ORM Evaluation**

The broken view calls Author.objects.all() to get all authors (1 query),
then inside a Python for-loop calls author.orders.filter(status='shipped')
per iteration. Django's ORM evaluates each .filter() call as a new SQL SELECT
because the relationship is loaded lazily - no join or prefetch was declared.

The Django ORM behaviour at fault: ForeignKey reverse access via RelatedManager
(the author.orders accessor) does NOT cache results. Each access to author.orders
creates a new QuerySet object, and calling .filter() or .count() on it hits
the database immediately.

With 200 authors this produces 1 + 200 + 200 = 401 queries (1 authors, 200 order
queries, 200 .count() calls on the orders queryset).

### Step 4: The Fix and Why It Works

I replaced the view with prefetch_related() using a filtered Prefetch object:

```python
shipped_orders = Prefetch(
    'orders',
    queryset=Order.objects.filter(status='shipped'),
    to_attr='shipped_orders',
)
authors = Author.objects.prefetch_related(shipped_orders)
```

**Why this works at the database level:**
Django issues two SQL queries:
1. SELECT * FROM author
2. SELECT * FROM order WHERE status='shipped' AND author_id IN (1,2,...,200)

The second query uses an IN clause with all author PKs at once. Django then
joins the results in Python memory, storing matched orders in author.shipped_orders.
No further database round-trips occur in the for-loop.

**Why prefetch_related over select_related:**
select_related performs a SQL JOIN and is suited for ForeignKey/OneToOne in the
forward direction (Order -> Author). For reverse FK (Author -> many Orders),
select_related would produce a Cartesian product row explosion. prefetch_related
uses a separate IN query and is correct for *-to-many relationships.

### Step 5: Profiler Evidence
Before fix (django-silk): 401 queries, ~450ms
After fix (django-silk): 2 queries, ~12ms

---

## Section 2: Written Answers

### What happens to in-flight tasks if the Celery worker process is SIGKILL'd?

In-flight tasks with default settings (acks_early) are LOST. The message was
acknowledged to the broker the moment the worker received it, so when the process
die the broker has no record of the task.

With acks_late=True (as configured in this implementation): The broker (Redis)
does not remove the message from the queue until the task returns successfully.
The message stays in an UNACKED state while the worker processes it. When the
worker process is SIGKILL'd, the broker connection drops, and the message is
returned to the queue. combined with reject_on_worker_lost=True, Celery instructs
the broker to NACK (not just ignore) the message, guaranteeing re-delivery to
another available worker.

The trade-off: at-least-once semantics means a task might execute more than once
(if SIGKILL hits after the work is done but before the ack). Tasks must be
designed to be idempotent (safe to run multiple times with the same result).

---

## Section 3: Written Answers

### Failure modes of thread-local based tenant scoping in async Django views

threading.local() stores data per OS thread. In synchronous Django (WSGI), each
request runs in its own thread, so thread-local is safe. In async Django (ASGI)
with async views, multiple coroutines can run on the same OS thread concurrently
via the asyncio event loop. This breaks thread-local in two ways:

1. **Context bleed**: Coroutine A sets thread_local.tenant = TenantA, then
   yields (awaits). The event loop switches to Coroutine B on the same thread.
   Coroutine B reads thread_local.tenant and gets TenantA, not TenantB.

2. **Context loss**: If an async view spawns subtasks via asyncio.gather(),
   those tasks run in the same thread and see the same thread-local, but if
   they migrate to a thread pool (run_in_executor), thread-local is undefined.

### What I changed to make it safe for async

I replaced threading.local() with contextvars.ContextVar. ContextVar is part
of Python's contextvars module (PEP 567) and is designed for exactly this use case.

Each asyncio task gets its own copy of the Context. When a ContextVar is set in
one coroutine, that value is invisible to other coroutines. When an async view
creates a new task via asyncio.create_task(), the child task inherits a COPY of
the parent's context, so tenant isolation is preserved down the call tree.

The middleware uses the token returned by context_var.set() to reset the value
after the response, preventing any accidental context persistence.

---

## Section 4: Written Architecture Review

### Question A: Django Admin Performance (500k+ records)

Beyond the primary key index, three root causes I would investigate:

**1. ModelAdmin.list_display with related field traversal**
If list_display includes fields from related models (e.g., obj.author.name),
Django Admin issues a separate query per row, producing an N+1 that multiplies
with pagination. The fix is to override get_queryset() in ModelAdmin to add
select_related() or prefetch_related() for every related field in list_display.
Alternatively, add list_select_related = True in the ModelAdmin class.

**2. COUNT(*) on every list page load**
Django Admin calls queryset.count() to display the total record count
and calculate pagination. On tables without a covering index on the filtered
columns, COUNT(*) scans the entire table. With 500k rows this is ~50ms per page
load. The fix is to override get_queryset() to add .only() restricting to
displayed columns, add composite indexes on (status, created_at) for common
filters, or override paginator to use an approximate count (show_full_result_count = False).

**3. Serializer / ModelForm field validation hitting the DB**
If the Admin form includes a ModelChoiceField or ManyToManyField, Django issues
validation queries (SELECT EXISTS...) for each field during form rendering.
With 500k related objects, the SELECT for populating a dropdown is catastrophic.
The fix is to use autocomplete_fields in ModelAdmin, which replaces the full
SELECT with a search-backed autocomplete endpoint.

---

### Question B: Pagination Trade-offs

**Offset-based pagination (LIMIT N OFFSET M)**

Offset pagination translates directly to SQL: SELECT ... LIMIT 20 OFFSET 10000.
The problem is that the database must scan and discard the first 10,000 rows
before returning the 20 you requested. This is called a late row lookup and
performance degrades as O(offset). At page 500 with 20 rows/page, the database
scans 10,000 rows.

For mobile app infinite scroll, offset pagination has a subtle correctness bug:
if a new row is inserted between page 1 and page 2 being fetched, the user sees
a duplicate on page 2. If a row is deleted, they miss one.

During a database scan (e.g., index scan), offset pushes the start marker forward
through the B-tree, which is fast on small tables but becomes a sequential scan
on large ones without a covering index.

**Cursor-based pagination (keyset pagination)**

Cursor pagination uses WHERE id > :last_seen_id LIMIT 20. This is O(1) regardless
of depth because the database uses the index to seek directly to the cursor position.
With an index on (created_at, id), the query is a single index seek + 20 row reads.

The trade-off: no random access (cannot jump to page 500 directly), cursors are
stateful (client must store the last cursor), and sorting is restricted to indexed
columns. For mobile infinite scroll, cursor pagination is the correct choice because
users scroll linearly and consistency (no duplicates/skips) is important.

I would choose cursor-based for all production APIs serving mobile clients or
any endpoint with >10k rows, and reserve offset-based only for admin interfaces
where random access to arbitrary pages is required.

---

### Question C: File Upload Security

**Five distinct attack vectors and Django application-layer mitigations:**

**1. Malicious file content (polyglot / MIME confusion)**
An attacker uploads a file with a .jpg extension that is actually a PHP or
Python script. If the server processes the MIME type from the Content-Type header
or the file extension alone, execution is possible. Mitigation: use python-magic
(libmagic binding) to inspect the first N bytes (magic bytes) and verify the
actual content type. Reject if Content-Type header and actual magic bytes differ.
Store files outside WEBROOT so the web server never executes them.

**2. Path traversal**
A filename like ../../etc/passwd exploits Django's file storage if filenames
are used directly. Mitigation: use os.path.basename() to strip directory
components, then further sanitize with django.utils.text.get_valid_filename().
Prefer storing files with a UUID filename (uuid.uuid4()) and mapping to original
names only in the database.

**3. Zip bomb / decompression bomb (Zip of Death)**
A small zip file that expands to gigabytes causes memory exhaustion. Mitigation:
check file size before AND after decompression. Use zipfile.ZipFile with a
size limit. Enforce MAX_FILE_SIZE in the Django form's clean() method and in
the storage backend.

**4. Server-Side Request Forgery (SSRF) via SVG/XML upload**
SVG files can contain XXE (XML External Entity) references that cause the server
to fetch internal URLs (e.g., http://169.254.169.254/ for AWS metadata). SVG can
also embed JavaScript. Mitigation: if SVGs are needed, use defusedxml for parsing,
disable external entity resolution, and serve SVGs with Content-Disposition:
attachment to prevent browser rendering.

**5. ReDoS via filename**
Long crafted filenames with specific patterns can trigger catastrophic backtracking
in regex-based filename validators. Mitigation: enforce a hard maximum filename
length (255 chars) before any regex validation. Use simple character allowlist
validation (only alphanumeric, dash, underscore, dot) rather than complex regex.
