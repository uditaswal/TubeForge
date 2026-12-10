# System design in the AI era

## 1. FAA NOTAM outage, 11 January 2023

**VERIFIED.** Contractors unintentionally deleted files while fixing a synchronization problem between the live and backup NOTAM databases, and the FAA paused domestic departures nationwide in the first such ground stop since 11 September 2001. [FAA NOTAM statements (11 and 19 January 2023)](https://www.faa.gov/newsroom/faa-notam-statement), [Senate Commerce Committee statement (14 February 2023)](https://www.commerce.senate.gov/press/dem/release/cantwell-the-faa-must-be-the-global-standard/).

## 2. CrowdStrike, 19 July 2024

**VERIFIED.** A faulty Rapid Response Content update for the Falcon sensor triggered Windows crashes, and Microsoft estimated that the update affected about 8.5 million Windows devices. [CrowdStrike preliminary review (24 July 2024, updated 25 July)](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/), [Microsoft estimate (20 July 2024)](https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/).

**VERIFIED.** CrowdStrike said it would stage Rapid Response Content releases starting with a small canary group, and its August root-cause analysis said checks across successive deployment rings were in place. [CrowdStrike preliminary review (24 July 2024, updated 25 July)](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/), [CrowdStrike root-cause analysis (6 August 2024)](https://www.crowdstrike.com/wp-content/uploads/2024/08/Executive-Summary_Root-Cause-Analysis_Channel-File-291.pdf#page=2).

## 3. AWS US East (N. Virginia), 19–20 October 2025

**VERIFIED.** A race condition in AWS's DNS automation left the regional DynamoDB endpoint with an empty DNS record, causing a 2-hour-52-minute DynamoDB API error window within a 14-hour-32-minute regional incident. AWS gives 11:48 p.m. PDT on 19 October through 2:20 p.m. PDT on 20 October for the regional incident, with the DynamoDB API error window ending at 2:40 a.m. PDT. [AWS post-event summary (undated, publicly available by 22 October 2025)](https://aws.amazon.com/message/101925/), [Amazon incident update (22 October 2025)](https://www.aboutamazon.com/news/aws/aws-service-disruptions-outage-update).

**VERIFIED.** Downdetector logged more than 17 million reports globally across tracked services, including about 2.5 million for AWS itself, from 00:00 UTC on 20 October to 09:15 UTC on 21 October. Ookla revised its earlier total of more than 16 million after a 48-hour review. [Ookla report (updated 22 October 2025)](https://www.ookla.com/articles/aws-outage-q4-2025).

## 4. AWS S3, 28 February 2017

**VERIFIED.** An incorrectly entered command argument took more S3 servers out of service in Northern Virginia than the operator intended. [AWS incident summary (undated, published by 2 March 2017)](https://aws.amazon.com/message/41926/).

## 5. Knight Capital, 1 August 2012

**VERIFIED.** A deployment missed one of Knight Capital's eight order-routing servers, allowing obsolete code to send erroneous orders for about 45 minutes and leading to more than $460 million in trading losses. [SEC administrative order (16 October 2013)](https://www.sec.gov/litigation/admin/2013/34-70694.pdf).

## 6. GitLab.com database deletion, 31 January 2017

**VERIFIED.** A GitLab engineer accidentally deleted primary PostgreSQL data while trying to restore replication, and failed routine backups forced GitLab to recover from a roughly six-hour-old snapshot it had copied to staging. The replica had already been wiped for rebuilding, the automated database dumps failed because their tool was older than the database, and Azure disk snapshots had never been enabled for the database servers. GitLab.com was down for about 18 hours, and the data loss affected database records such as issues and comments. [GitLab postmortem (10 February 2017)](https://about.gitlab.com/blog/postmortem-of-database-outage-of-january-31/).

## 7. Facebook, 4 October 2021

**VERIFIED.** A maintenance command disconnected Facebook's backbone, causing its DNS sites to withdraw their BGP routes, and Kentik observed a global service outage of nearly six hours. Cloudflare observed that its public resolver could not resolve facebook.com for about 5½ hours, from roughly 15:50 to 21:20 UTC. [Meta engineering report (5 October 2021)](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/), [Kentik network measurements (5 October 2021)](https://www.kentik.com/blog/facebooks-historic-outage-explained/), [Cloudflare resolver measurements (4 October 2021)](https://blog.cloudflare.com/october-2021-facebook-outage/).

## 8. Cloudflare, 18 November 2025

**VERIFIED.** A ClickHouse permissions change produced duplicate rows in Cloudflare's Bot Management feature file, and distributing the oversized file caused proxy errors because it exceeded a 200-feature limit. [Cloudflare postmortem (18 November 2025)](https://blog.cloudflare.com/18-november-2025-outage/).

## 9. Designing Data-Intensive Applications

**VERIFIED.** Martin Kleppmann defines reliability as continuing to work correctly despite faults, scalability as having ways to handle growing load, and maintainability as making the system possible for people to operate, understand, and change over time. [First edition, chapter 1 (March 2017)](https://www.oreilly.com/library/view/designing-data-intensive-applications/9781491903063/ch01.html).

**VERIFIED.** Kleppmann's historical Twitter example describes a move toward precomputing most home timelines when posts arrive and merging in posts from accounts with very large followings when a user reads the timeline. The November 2012 figures in the book are 4,600 posts/s on average, over 12,000 posts/s at peak, and 300,000 home-timeline reads/s. At about 75 follower deliveries per post on average, full fan-out would imply about 345,000 timeline-cache writes/s at average posting load, with some accounts exceeding 30 million followers. [First edition, chapter 1 (March 2017)](https://www.oreilly.com/library/view/designing-data-intensive-applications/9781491903063/ch01.html), [Twitter engineer Raffi Krikorian's talk (November 2012, published 3 April 2013)](https://www.infoq.com/presentations/Twitter-Timeline-Scalability/).

**VERIFIED.** One example record takes 81 bytes as compact JSON, 33 bytes as Protocol Buffers, and 32 bytes as Avro binary in the book's comparison of record encodings. The counts are for the illustrated record encoding, with any separately supplied schema and transport or container framing outside the count. [First edition, chapter 4 (March 2017)](https://www.oreilly.com/library/view/designing-data-intensive-applications/9781491903063/ch04.html).

First-edition chapters for further reading (March 2017). [Publisher's table of contents](https://www.oreilly.com/library/view/designing-data-intensive-applications/9781491903063/).

- 1. Reliable, Scalable, and Maintainable Applications
- 4. Encoding and Evolution
- 5. Replication
- 6. Partitioning
- 7. Transactions
- 8. The Trouble with Distributed Systems
- 9. Consistency and Consensus

## 10. CAP theorem

**VERIFIED.** Brewer conjectured in 2000 and Gilbert and Lynch proved in 2002 that when a distributed system is partitioned, it cannot guarantee both linearizable consistency and an eventual successful response to every request at a nonfailed node. A real network partition is a failure condition the system must contend with, so design decisions concern behavior while communication is broken. [Brewer's PODC keynote slides (19 July 2000)](https://people.eecs.berkeley.edu/~brewer/cs262b-2004/PODC-keynote.pdf), [Gilbert and Lynch's proof (June 2002)](https://groups.csail.mit.edu/tds/papers/Gilbert/Brewer6.pdf).

## 11. ACID transactions

**VERIFIED.** Atomicity makes a transaction all-or-nothing, consistency preserves the database's rules, isolation governs what concurrent transactions can observe, and durability keeps committed effects through failures covered by the system's guarantees. [Härder and Reuter, Principles of Transaction-Oriented Database Recovery (December 1983)](https://www.cs.cmu.edu/~dga/15-712/F07/papers/haerder83.pdf).

## 12. Capacity and latency rules of thumb

**VERIFIED.** Hundreds of requests per second is an illustrative starting point for a small static-file workload, with one benchmark measuring about 182 for Apache, 440 for Nginx, and 640 for Static Web Server. The benchmark used a 1 KiB file, ten client connections, and a 75 millicore CPU and 512 MiB memory allocation per server, so measure your own endpoint at its target tail latency and error rate before choosing a capacity figure. [Cloud Native Bench, IEEE CloudNet (2023), static-file results](https://www.esat.kuleuven.be/cosic/projects/mozaik/wp-content/uploads/sites/2/2023/12/IEEE_CloudNet_2023__Cloud_Native_Bench.pdf#page=6).

**VERIFIED.** A separate WordPress benchmark measured about 115–185 requests per second on its tested 4-vCPU Google Cloud VMs. This range applies to the test workload and configurations. [Principled Technologies benchmark (March 2021)](https://www.principledtechnologies.com/Intel/Cascade-Lake-WordPress-GCP-science-0321.pdf#page=1).

**VERIFIED.** Google's rough latency estimates put a RAM access at about 100 ns, a random 4 KiB SSD read at 20 µs, a round trip within a data center at 0.5 ms, and an intercontinental TCP round trip at about 150 ms. These are back-of-the-envelope figures that depend on the hardware, workload and route. [Google SRE latency reference card (undated)](https://sre.google/static/pdf/rule-of-thumb-latency-numbers-a4.pdf), [Google SRE classroom exercise (undated)](https://sre.google/classroom/distributed-pubsub/).

## 13. Kubernetes pods and cost

**VERIFIED.** A pod is Kubernetes' smallest deployable unit, resource requests guide where the scheduler places it, and resource limits cap resource usage through mechanisms such as CPU throttling or termination for exceeding memory limits. [Kubernetes Pods documentation (updated 11 October 2026)](https://kubernetes.io/docs/concepts/workloads/pods/), [Kubernetes resource management documentation (updated 3 December 2026)](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/).

**VERIFIED.** To cost 100 pods, start with peak traffic, measured per-pod throughput at the latency target, headroom for spikes, and enough capacity across nodes or zones to survive the intended failure. Compare the requested CPU and memory with usable node capacity and scheduling constraints, then estimate compute, storage, and network costs under the provider's billing model, including whether compute is billed by node or by pod resources. [Kubernetes topology spread documentation (updated 27 October 2025)](https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/), [AWS EKS compute cost guidance (undated)](https://docs.aws.amazon.com/eks/latest/best-practices/cost-opt-compute.html).

## 14. Recovery objectives and MTTR

**VERIFIED.** Recovery time objective (RTO) is the target time to restore service after a disruption, recovery point objective (RPO) is the oldest acceptable point to which data can be restored, and mean time to repair or restore (MTTR) is the average measured time to recover across incidents. For example, a 15-minute RPO means the system should be recoverable to a point no more than 15 minutes before the disruption. Define the start and end events each time you use MTTR because the abbreviation has several expansions. [NIST SP 800-34 Rev. 1 (May 2010, updated 11 November 2010)](https://csrc.nist.gov/pubs/sp/800/34/r1/upd1/final), [IBM MTTR definitions (17 December 2024, updated 27 January 2026)](https://www.ibm.com/think/topics/mttr).

## 15. How often changes trigger outages

**VERIFIED.** In Google's 2010–2017 sample of thousands of postmortems, binary pushes accounted for 37% of outage triggers and configuration pushes for 31%, or 68% combined. The sample describes Google's recorded triggers. [The Site Reliability Workbook, appendix C (2018)](https://sre.google/workbook/postmortem-analysis/).

## Do not say

- “The FAA grounded every plane in the air.” The stop paused domestic departures.
- “Microsoft pushed the update” or “8.5 million is an exact count.” CrowdStrike shipped the content update and Microsoft estimated the reach.
- “DynamoDB was down for 15 hours” or “17 million AWS customers were affected.” The longer window covers the regional incident and the count covers reports across tracked services.
- “The S3 command destroyed servers,” “Knight lost $460 million in cash in an instant,” or “GitLab lost all its repositories.” The sources describe servers taken out of service, trading losses from unwanted positions, and lost database changes, respectively.
- “Facebook's DNS servers crashed” or “a cyberattack took Cloudflare down on 18 November.” The operators traced the incidents to internal changes.
- “Those are Twitter's current traffic numbers” or “Avro always saves 49 bytes over JSON.” Both figures come from specific examples.
- “CAP means pick any two at all times” or “ACID consistency and CAP consistency are the same property.”
- “Every web server handles 1,000 requests per second” or “100 pods cost a fixed amount.”
- “RTO is the amount of data you can lose” or “MTTR is a recovery target.”
- “Configuration causes 70% of all outages.” Google's sample reports 31% for configuration pushes and 68% for binary and configuration pushes combined.
