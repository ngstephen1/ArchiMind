# Public Town rehearsal

Town is available at [the public Vercel URL](https://archimind-town-walkthrough.vercel.app/). The backend runs on Cloud Run revision `town-api-00001-tsp` using image tag `77547ac`. Supabase authenticates users and stores the durable revision and job queue in PostgreSQL. The Vercel deployment was built from the same frontend source as that commit.

Two browser contexts signed in as separate Supabase users. Each submitted a live design prompt, applied a validated plan, changed the salon walls to dark green, and reopened saved revision 2. The saved-design chatbot identified four modeled positions at each referenced table. Both accounts received 409 on a stale edit and 404 when requesting the other account’s revision or bookmarks. Anonymous access returned 401. The hosted renderer reported it was unavailable. Local Blender remains available separately.

The desktop run used 1440 × 1000 and the narrow run used 390 × 844. The two users were created for the test as confirmed accounts. Self-service confirmation email delivery was outside this run.

[Desktop answer](public-desktop.jpg) · [Narrow answer](public-mobile.jpg) · [Test results](public-smoke.json) · [Deployment guide](../../developer/TOWN.md)
