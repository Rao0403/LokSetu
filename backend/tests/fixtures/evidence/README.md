# Synthetic Evidence Fixtures

`service.html` is fictional test content. It tests HTML article selection, ASP.NET form wrappers, headings, tables, Unicode and removal of navigation, scripts and form controls. It is not an official source snapshot.

PDF fixtures are generated in memory with pypdf during tests. Network fixtures use httpx MockTransport with explicit synthetic government hostnames and injected public-DNS responses. S3 uses an in-memory client. No test accesses government sites, AWS, or provider credentials.
