# gunicorn reads this file by itself. Threads, because most of a request is spent waiting for DNS and other lookups.
threads = 8
