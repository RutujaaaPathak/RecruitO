"""Synthetic people, searches and questions for the offline evaluation of candidate retrieval. No real data.

Written by hand by the author of the engine, so the figures compare methods on this data and predict nothing about hiring.

Labels come from hidden attributes that no method reads: the true field of a person and the skills they truly have.
    2  the field of the search, with at least two thirds of its core skills
    1  the same field with fewer of them, or a neighbouring field with at least half of them
    0  everybody else, also people who only list popular skills
The splits share no field, person, wording of a search or question. Only DEV was used to choose anything. HELD had
been measured once when the reading of described work was corrected on DEV, so FRESH was written and measured after that.
"""
import random

# field: titles | core skills | other skills | neighbours | sentences about work. {s} takes a true skill. Some sentences name no skill at all.
FIELDS = dict(DEV="""
backend; Backend Developer, Python Developer, API Engineer; Python, FastAPI, PostgreSQL; Docker, Redis, Git; devops, data; Built booking services with {s} that answer thousands of requests a minute.|Designed endpoints and kept slow queries under control for an order system.|Moved a payment service to {s} without downtime.
frontend; Frontend Developer, UI Engineer, React Developer; React, TypeScript, CSS; HTML, JavaScript, Figma; mobile; Built accessible screens with {s} for a student portal.|Turned design files into responsive pages used on phones and desktops.|Cut the first load of the shop from six to two seconds with {s}.
devops; DevOps Engineer, Site Reliability Engineer, Platform Engineer; Docker, Kubernetes, Terraform; Linux, AWS, CI/CD; backend; Ran clusters with {s} for forty services.|Automated releases so that a rollback takes one minute.|Wrote {s} modules that every team reuses.
data; Data Analyst, BI Analyst, Reporting Analyst; SQL, Power BI, Excel; Python, Tableau, Statistics; backend, ml; Prepared weekly dashboards with {s} for regional sales managers.|Found why repeat purchases fell and explained it to the leadership.|Cleaned survey answers with {s} before each release.
ml; Machine Learning Engineer, Applied Scientist, ML Developer; Python, PyTorch, scikit-learn; NLP, SQL, Docker; data; Trained models with {s} that sort support tickets.|Measured drift every week and retrained when quality fell.|Served predictions built with {s} behind a small service.
mobile; Android Developer, Mobile Developer, App Developer; Kotlin, Android, Firebase; Java, REST API, Git; frontend; Released a travel app written with {s} to the store.|Reduced crashes on older phones by two thirds.|Added offline sync with {s} for field workers.
""",HELD="""
testing; QA Engineer, Test Automation Engineer, Software Tester; Selenium, Java, Testing; Jira, SQL, Postman; javadev; Automated checkout checks with {s} for an online store.|Stopped three broken releases by exploring the product before launch.|Kept the nightly suite written with {s} under ten minutes.
javadev; Java Developer, Spring Developer, Enterprise Developer; Java, Spring Boot, MySQL; Hibernate, Kafka, Docker; testing, nodedev; Maintained banking services in {s}.|Split a large ledger application into smaller parts one release at a time.|Tuned {s} for month-end settlement.
nodedev; Node.js Developer, Server Side Developer, JavaScript Developer; Node.js, MongoDB, REST API; Express, Redis, Git; javadev; Created delivery tracking services with {s}.|Kept thousands of open connections alive for a live chat.|Modelled orders in {s} for a food app.
security; Security Analyst, Application Security Engineer, Security Engineer; Cybersecurity, Linux, Networking; Python, AWS, Docker; cloud; Reviewed services for weaknesses with {s} knowledge and followed every fix.|Led the response when customer accounts were attacked.|Hardened servers through {s} baselines.
cloud; Cloud Engineer, AWS Engineer, Cloud Administrator; AWS, Terraform, Linux; Azure, Docker, Networking; security; Moved forty servers to {s} over two quarters.|Halved the monthly hosting bill by removing idle machines.|Described every environment in {s}.
vision; Computer Vision Engineer, Image Processing Developer, Vision Developer; Computer Vision, Python, OpenCV; TensorFlow, C++, Docker; nodedev; Detected damaged parcels on a conveyor with {s}.|Measured plant growth from drone pictures.|Sped up a camera pipeline written with {s}.
""",FRESH="""
network; Network Engineer, Network Administrator, Infrastructure Engineer; Networking, Linux, Cisco; AWS, Python, Docker; support; Rebuilt the office network of twelve branches with {s}.|Found the cause of nightly outages by reading traffic captures.|Wrote {s} checks that warn before a link fails.
support; Support Engineer, IT Support Specialist, Help Desk Analyst; Linux, Jira, Communication; Networking, SQL, Excel; network; Answered three hundred requests a month and kept notes in {s}.|Explained difficult faults to customers in plain words.|Cut waiting time by sorting requests with {s}.
bigdata; Data Engineer, Big Data Developer, ETL Developer; Spark, Python, SQL; Kafka, Airflow, AWS; dba; Moved nightly loads to {s} so that reports are ready at seven.|Joined records from nine source systems and removed duplicates.|Streamed click events with {s}.
dba; Database Administrator, Database Engineer, SQL Developer; PostgreSQL, SQL, Oracle; Linux, Python, MySQL; bigdata; Restored a damaged database in forty minutes with {s}.|Planned an upgrade without closing the shop.|Rewrote slow {s} statements for the billing team.
design; Product Designer, UX Designer, Interface Designer; Figma, UX Design, Prototyping; HTML, CSS, User Research; writing; Drew and tested screens in {s} for a clinic.|Watched twenty people use the product and removed four steps.|Kept a shared component library in {s}.
""")
# field | search. The words are those of a recruiter; the second half names no technology.
SEARCHES = dict(DEV="""
backend | Python developer with FastAPI and PostgreSQL in Pune
backend | Backend engineer, Python required, Docker preferred
backend | Someone who designs services and keeps database queries fast
frontend | React developer with TypeScript
frontend | UI engineer with React and CSS, remote
frontend | Person who turns designs into accessible web pages
devops | DevOps engineer with Kubernetes and Terraform
devops | Platform engineer, Docker required, AWS preferred
devops | Engineer who automates releases and runs clusters reliably
data | Data analyst with SQL and Power BI
data | Reporting analyst, Excel and SQL, in Pune
data | Analyst who explains sales trends to managers with dashboards
ml | Machine learning engineer with PyTorch and Python
ml | Someone who trains models and watches their quality in production
mobile | Android developer with Kotlin
mobile | Developer who has released phone apps to a store
""",HELD="""
testing | QA engineer with Selenium and Java
testing | Test automation engineer, Selenium required, Jira preferred
testing | Person who finds defects before a release goes out
javadev | Java developer with Spring Boot and MySQL
javadev | Spring developer, Java required, Kafka preferred, in Pune
javadev | Engineer for banking systems who can break up a large old application
nodedev | Node.js developer with MongoDB
nodedev | Server side developer, Node.js and REST API, remote
nodedev | Developer for real-time chat and delivery tracking services
security | Security engineer with Linux and Networking
security | Analyst who handles attacks and reviews services for weaknesses
cloud | Cloud engineer with AWS and Terraform
cloud | Engineer who moves servers to the cloud and lowers hosting costs
vision | Computer vision engineer with OpenCV and Python
vision | Developer who recognises objects in camera pictures
""",FRESH="""
network | Network engineer with Cisco and Linux
network | Infrastructure engineer, Networking required, AWS preferred
network | Someone who finds out why connections between offices fail
support | IT support specialist with Jira and Linux
support | Person who helps customers with technical faults and explains them simply
bigdata | Data engineer with Spark and Python
bigdata | ETL developer, SQL required, Kafka preferred
bigdata | Engineer who combines data from many systems every night
dba | Database administrator with PostgreSQL and Oracle
dba | Engineer who restores damaged databases and plans upgrades
design | UX designer with Figma and Prototyping
design | Someone who watches users and simplifies the screens
""")
VAGUE = ["Open to new opportunities","Motivated professional","Looking for a good team","Engineer who likes hard problems"]
PLACES = ["Pune","Mumbai","Bengaluru","Hyderabad","Chennai"]


def fields(split):
    out = {}
    for line in FIELDS[split].strip().splitlines():
        name,titles,core,other,near,work = (x.strip() for x in line.split(";"))
        cut = lambda t: [x.strip() for x in t.split(",")]
        out[name] = dict(titles=cut(titles),core=cut(core),other=cut(other),near=cut(near),work=[x.strip() for x in work.split("|")])
    return out


def people(split, each=16, seed=10):
    """Half of a field is strong, a quarter partial. A quarter lists skills of another field without having them."""
    rnd, out, all_ = random.Random(f"{split}{seed}"), [], fields(split)
    for name,f in all_.items():
        for n in range(each):
            kind = ("strong","strong","partial","lister")[n%4]
            true = f["core"]+rnd.sample(f["other"],2) if kind=="strong" else rnd.sample(f["core"],1)+rnd.sample(f["other"],1) if kind=="partial" else f["core"][:]
            # What is written differs from what is true: strong people leave skills out, listers add some.
            said = [s for s in true if kind!="strong" or rnd.random()<.7]
            if kind=="lister":
                other = all_[rnd.choice([x for x in all_ if x!=name and x not in f["near"]])]
                said += other["core"]
            work = [w.format(s=rnd.choice(true)) for w in rnd.sample(f["work"],2 if kind!="partial" else 1)]
            rnd.shuffle(said)
            out.append(dict(field=name,true=true,kind=kind,headline=rnd.choice(f["titles"]) if rnd.random()<.65 else rnd.choice(VAGUE),roles=[rnd.choice(f["titles"])] if rnd.random()<.5 else [],
                technologies=said,work=work,place=rnd.choice(PLACES) if rnd.random()<.8 else None,mode=rnd.choice(["remote","hybrid","onsite"]) if rnd.random()<.6 else None))
    rnd.shuffle(out)
    return out


def searches(split):
    return [tuple(x.strip() for x in line.split("|")) for line in SEARCHES[split].strip().splitlines()]


def grade(split, person, field):
    f = fields(split)[field]
    share = len(set(person["true"])&set(f["core"]))/len(f["core"])
    if person["field"]==field:
        return 2 if share>=2/3 else 1
    return 1 if person["field"] in f["near"] and share>=.5 else 0


# Questions about one person. (passages, [(question, number of the right passage or None when the material does not say)])
QUESTIONS = dict(DEV=[
    (["Built an inventory service with Python and FastAPI that reserves stock for 200 shops.","Tuned PostgreSQL indexes and cut a report from 40 to 3 seconds.","Mentored two interns during a summer programme.","Bachelor of Engineering in Computer Science, 2021.","Containerised the services with Docker and wrote the release script.","Gave a talk about testing at a local meetup."],
     [("Have they used PostgreSQL?",1),("Which web framework did they build services with?",0),("Did they guide junior colleagues?",2),("What did they study?",3),("Do they have Docker experience?",4),("Have they spoken in public?",5),("Do they know Kubernetes?",None),("Have they worked with Salesforce?",None),("Which foreign languages do they speak?",None),("Have they managed a budget?",None)]),
    (["Prepared weekly dashboards in Power BI for sales managers.","Wrote SQL queries that join orders with returns.","Interviewed twelve customers to understand late payments.","Certified in Google Data Analytics.","Reduced manual Excel work with a small Python script."],
     [("How do they present results to managers?",0),("Do they have SQL experience?",1),("Have they talked to customers?",2),("Do they hold a certificate?",3),("Do they know Python?",4),("Do they have experience with Tableau?",None),("Have they led a team?",None),("Do they know React?",None)])],
HELD=[
    (["Automated browser tests with Selenium and Java for an online store.","Reported defects in Jira and agreed on priorities with developers.","Organised the test plan for a release in four countries.","Diploma in Information Technology, 2019.","Checked service interfaces with Postman before each launch.","Volunteers as a mathematics tutor for school children."],
     [("Have they used Selenium?",0),("Which tool did they use to track bugs?",1),("Have they planned testing for a large release?",2),("What is their education?",3),("Do they have Postman experience?",4),("Do they do any volunteering?",5),("Do they know Cypress?",None),("Have they worked with Oracle databases?",None),("What salary do they expect?",None),("Have they published research papers?",None)]),
    (["Moved forty servers to AWS over two quarters.","Described every environment in Terraform and reviewed changes with the team.","Lowered the hosting bill by half by switching off idle machines.","AWS Certified Solutions Architect.","On call every third week and wrote the incident reports."],
     [("Do they have Terraform experience?",1),("Have they saved money for a company?",2),("Have they done a cloud migration?",0),("Which certification do they hold?",3),("Did they handle incidents?",4),("Do they know Azure?",None),("Have they built mobile apps?",None),("Do they know MongoDB?",None)])],
# Written after the similarity limit was changed on DEV, because HELD had been seen once by then.
FRESH=[
    (["Released a travel app written in Kotlin that 30,000 people use.","Fixed crashes on older phones together with the support team.","Taught Android basics to second-year students on weekends.","Master of Computer Applications, Pune University, 2020.","Stored offline data with SQLite and synchronised it later.","Won the city hackathon with a bus arrival app."],
     [("Do they know Kotlin?",0),("Where did they go to university?",3),("Do they have teaching experience?",2),("Have they won any prizes?",5),("How did they improve app stability?",1),("Do they know Swift?",None),("Have they worked with SAP?",None),("Are they willing to travel abroad?",None),("Who was their last manager?",None)]),
    (["Trained models with PyTorch that sort support tickets by urgency.","Labelled 4,000 examples with two colleagues and measured agreement.","Served predictions from a small FastAPI service.","Wrote a paper on Hindi text classification for a workshop.","Watched model quality every week and retrained when it fell.","Volunteered at a food bank during the floods."],
     [("Have they used PyTorch?",0),("Have they published research?",3),("How did they monitor their models?",4),("Did they prepare training data?",1),("Have they helped a charity?",5),("Do they know Hadoop?",None),("Have they negotiated contracts with suppliers?",None),("What is their notice period?",None)])])
