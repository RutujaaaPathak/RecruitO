"""Reviewed public links. Minutes describe a study block, not a video's runtime."""
from hashlib import sha256

LINKS = [
    ["Excel","Excel help and learning","https://support.microsoft.com/en-us/excel","Documentation","English","Beginner"],
    ["SQL","SQL tutorial","https://www.postgresql.org/docs/current/tutorial-sql.html","Tutorial","English","Beginner"],
    ["Joins","Joining tables","https://www.postgresql.org/docs/current/tutorial-join.html","Documentation","English","Beginner"],
    ["Subqueries","Subquery expressions","https://www.postgresql.org/docs/current/functions-subquery.html","Documentation","English","Intermediate"],
    ["Window functions","Window functions tutorial","https://www.postgresql.org/docs/current/tutorial-window.html","Tutorial","English","Intermediate"],
    ["Python","The Python tutorial","https://docs.python.org/3/tutorial/","Tutorial","English","Beginner"],
    ["NumPy","NumPy quickstart","https://numpy.org/doc/stable/user/quickstart.html","Tutorial","English","Beginner"],
    ["Pandas","Ten minutes to pandas","https://pandas.pydata.org/docs/user_guide/10min.html","Tutorial","English","Beginner"],
    ["Data cleaning","Working with missing data","https://pandas.pydata.org/docs/user_guide/missing_data.html","Documentation","English","Intermediate"],
    ["Data visualization","Plot types","https://matplotlib.org/stable/plot_types/index.html","Documentation","English","Beginner"],
    ["Power BI","Power BI learning paths","https://learn.microsoft.com/en-us/training/powerplatform/power-bi/","Documentation","English","Beginner"],
    ["Business understanding","Understanding user needs","https://www.gov.uk/service-manual/user-research/start-by-learning-user-needs","Article","English","Beginner"],
    ["Requirements gathering","User stories and acceptance criteria","https://www.gov.uk/service-manual/agile-delivery/writing-user-stories","Article","English","Beginner"],
    ["Process mapping","Process mapping guide","https://www.atlassian.com/work-management/project-management/process-mapping","Article","English","Beginner"],
    ["Machine learning","Machine learning crash course","https://developers.google.com/machine-learning/crash-course","Course","English","Beginner"],
    ["Scikit-learn","Getting started with scikit-learn","https://scikit-learn.org/stable/getting_started.html","Documentation","English","Beginner"],
    ["NLP,LLMs","Hugging Face LLM course","https://huggingface.co/learn/llm-course/chapter1/1","Course","English","Intermediate"],
    ["RAG","Retrieval augmented generation","https://huggingface.co/docs/transformers/model_doc/rag","Documentation","English","Intermediate"],
    ["AI evaluation","Evaluation best practices","https://platform.openai.com/docs/guides/evaluation-best-practices","Documentation","English","Intermediate"],
    ["ETL","Data integration and ETL","https://aws.amazon.com/what-is/etl/","Article","English","Beginner"],
    ["Data modeling","Star schema design","https://learn.microsoft.com/en-us/power-bi/guidance/star-schema","Article","English","Intermediate"],
    ["Spark","Spark quick start","https://spark.apache.org/docs/latest/quick-start.html","Documentation","English","Beginner"],
    ["Airflow","Airflow tutorial","https://airflow.apache.org/docs/apache-airflow/stable/tutorial/index.html","Tutorial","English","Beginner"],
    ["Git","Pro Git book","https://git-scm.com/book/en/v2","Documentation","English","Beginner"],
    ["Java","Learn Java","https://dev.java/learn/","Documentation","English","Beginner"],
    ["C++","Learn C++","https://www.learncpp.com/","Tutorial","English","Beginner"],
    ["Algorithms","Introduction to algorithms","https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-fall-2011/","Course","English","Beginner"],
    ["Testing","Getting started with pytest","https://docs.pytest.org/en/stable/getting-started.html","Tutorial","English","Beginner"],
    ["REST API","Web API design","https://learn.microsoft.com/en-us/azure/architecture/best-practices/api-design","Article","English","Beginner"],
    ["FastAPI","FastAPI tutorial","https://fastapi.tiangolo.com/tutorial/","Tutorial","English","Beginner"],
    ["PostgreSQL","PostgreSQL tutorial","https://www.postgresql.org/docs/current/tutorial.html","Tutorial","English","Beginner"],
    ["System design","Architecture patterns","https://learn.microsoft.com/en-us/azure/architecture/patterns/","Documentation","English","Intermediate"],
    ["HTML","HTML basics and reference","https://developer.mozilla.org/en-US/docs/Web/HTML","Documentation","English","Beginner"],
    ["CSS","CSS reference","https://developer.mozilla.org/en-US/docs/Web/CSS","Documentation","English","Beginner"],
    ["JavaScript","JavaScript guide","https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide","Documentation","English","Beginner"],
    ["TypeScript","TypeScript handbook","https://www.typescriptlang.org/docs/handbook/intro.html","Documentation","English","Beginner"],
    ["React","Learn React","https://react.dev/learn","Documentation","English","Beginner"],
    ["Node.js","Introduction to Node.js","https://nodejs.org/en/learn/getting-started/introduction-to-nodejs","Documentation","English","Beginner"],
    ["Linux","Linux command line for beginners","https://ubuntu.com/tutorials/command-line-for-beginners","Tutorial","English","Beginner"],
    ["Networking","How the internet works","https://developer.mozilla.org/en-US/docs/Learn_web_development/Howto/Web_mechanics/How_does_the_Internet_work","Article","English","Beginner"],
    ["Docker","Docker getting started","https://docs.docker.com/get-started/","Tutorial","English","Beginner"],
    ["Kubernetes","Kubernetes basics","https://kubernetes.io/docs/tutorials/kubernetes-basics/","Tutorial","English","Beginner"],
    ["CI/CD","Understanding GitHub Actions","https://docs.github.com/en/actions/about-github-actions/understanding-github-actions","Documentation","English","Intermediate"],
    ["AWS","AWS getting started","https://aws.amazon.com/getting-started/","Documentation","English","Beginner"],
    ["Terraform","Terraform tutorials","https://developer.hashicorp.com/terraform/tutorials","Tutorial","English","Beginner"],
    ["Monitoring","Prometheus overview","https://prometheus.io/docs/introduction/overview/","Documentation","English","Beginner"],
    ["Portfolio project","Writing a project README","https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes","Documentation","English","Beginner"],
    ["Python","CS50 introduction to programming with Python","https://cs50.harvard.edu/python/","Course","English","Beginner"],
    ["SQL,Joins,Subqueries","CS50 introduction to databases","https://cs50.harvard.edu/sql/","Course","English","Beginner"],
    ["SQL,Joins","SQLBolt interactive lessons","https://sqlbolt.com/","Exercise","English","Beginner"],
    ["Python","Python data structures","https://docs.python.org/3/tutorial/datastructures.html","Documentation","English","Beginner"],
    ["JavaScript,HTML,CSS","Web development curriculum","https://developer.mozilla.org/en-US/docs/Learn_web_development","Course","English","Beginner"],
    ["React","Build a tic-tac-toe game","https://react.dev/learn/tutorial-tic-tac-toe","Exercise","English","Beginner"],
    ["Statistics,Data visualization","Exploratory data analysis","https://www.itl.nist.gov/div898/handbook/eda/eda.htm","Article","English","Intermediate"],
    ["Python","Python tutorial in Spanish","https://docs.python.org/es/3/tutorial/","Tutorial","Spanish","Beginner"],
    ["Python","Python tutorial in French","https://docs.python.org/fr/3/tutorial/","Tutorial","French","Beginner"],
    ["Git","Pro Git in Spanish","https://git-scm.com/book/es/v2","Documentation","Spanish","Beginner"],
    ["SQL","SQL course","https://www.youtube.com/watch?v=HXV3zeQKqGY","Video","English","Beginner"],
    ["Python","Python course","https://www.youtube.com/watch?v=rfscVS0vtbw","Video","English","Beginner"],
    ["JavaScript","JavaScript course","https://www.youtube.com/watch?v=PkZNo7MFNFg","Video","English","Beginner"],
    ["Git","Git and GitHub","https://www.youtube.com/watch?v=RGOj5yH7evk","Video","English","Beginner"],
    ["Machine learning","Machine learning","https://www.youtube.com/playlist?list=PLoROMvodv4rMiGQp3WXShtMGgzqpfVfbU","Playlist","English","Beginner"],
    ["Algorithms","MIT algorithms","https://www.youtube.com/playlist?list=PL8B24C31197EC371C","Playlist","English","Beginner"],
    ["SQL","SQL playlist","https://www.youtube.com/playlist?list=PL08903FB7ACA1C2FB","Playlist","English","Beginner"],
    ["Deep learning","Neural networks","https://developers.google.com/machine-learning/crash-course/neural-networks","Course","English","Intermediate"],
    ["Probability,Statistics,Quantitative reasoning","Introduction to probability","https://ocw.mit.edu/courses/6-041sc-probabilistic-systems-analysis-and-applied-probability-fall-2013/","Course","English","Beginner"],
    ["Portfolio project,Interview preparation","Technical interview handbook","https://www.techinterviewhandbook.org/","Article","English","Beginner"],
    ["Python","Python course in Hindi","https://www.youtube.com/watch?v=UrsmFxEIp5k","Video","Hindi","Beginner"],
    ["HTML,CSS","HTML and CSS","https://www.youtube.com/watch?v=G3e-cpL7ofc","Video","English","Beginner"],
    ["React","React course","https://www.youtube.com/watch?v=bMknfKXIFA8","Video","English","Beginner"],
    ["Docker","Docker tutorial","https://www.youtube.com/watch?v=3c-iBn73dDE","Video","English","Beginner"],
    ["Java","Java intro","https://www.youtube.com/watch?v=eIrMbAQSU34","Video","English","Beginner"],
    ["C++","C++ fundamentals","https://www.youtube.com/watch?v=vLnPwxZdW4Y","Video","English","Beginner"],
    ["Pandas,Data cleaning,Python","Pandas tutorial","https://www.youtube.com/watch?v=vmEHCJofslg","Video","English","Beginner"],
    ["NumPy","NumPy tutorial","https://www.youtube.com/watch?v=QUT1VHiLmmI","Video","English","Beginner"],
    ["Kubernetes","Kubernetes course","https://www.youtube.com/watch?v=X48VuDVv0do","Video","English","Beginner"],
    ["System design","System design basics","https://www.youtube.com/watch?v=F2FmTdLtb_4","Video","English","Intermediate"],
    ["Git","Git in French","https://git-scm.com/book/fr/v2","Documentation","French","Beginner"],
    ["SQL,Joins,Subqueries,Window functions","SQL exercises","https://pgexercises.com/","Exercise","English","Beginner"],
    ["Python,Testing","Python exercises","https://exercism.org/tracks/python","Exercise","English","Beginner"],
    ["Statistics,Probability","Statistics and probability","https://www.youtube.com/watch?v=xxpc-HPKN28","Video","English","Beginner"],
    ["Data visualization,Power BI","Power BI","https://www.youtube.com/watch?v=AGrl-H87pRU","Video","English","Beginner"],
]

PRACTICE = {
    "walkthrough": ("Guided walkthrough", "Beginner", 10,
                    "Study one worked example of {topic}. Write the key steps in your own words, then reproduce them without notes. Goal: {target}"),
    "lab": ("Practice lab", "Intermediate", 25,
            "Create a small example using {topic}. Define the expected result first, try a typical and an unusual input and document the differences. Goal: {target}"),
    "project": ("Project challenge", "Experienced", 45,
                "Design two approaches using {topic} for a realistic project. Compare their trade-offs, demonstrate a failure mode and record evidence for this outcome: {target}"),
    "review": ("Explain it back", "Beginner", 5,
               "Explain {topic} to a new teammate in three sentences. Add one example and one common mistake. Check your explanation against this outcome: {target}"),
}


def key(url):
    return sha256(url.encode()).hexdigest()


def seed(conn, tables):
    resources, links = tables[:2]
    for topics, title, url, kind, language, level in LINKS:
        conn.execute(resources.insert().values(
            key=key(url), title=title, url=url, kind=kind, language=language,
            level=level, cost="Free", source="Curated", quality=0.95 if kind=="Documentation" else 0.85,
            minutes={"Article":10, "Documentation":15, "Course":30}.get(kind, 20)))
        for topic in topics.split(","):
            conn.execute(links.insert().values(topic=topic, resource=key(url)))
    for name, (title, level, minutes, _) in PRACTICE.items():
        conn.execute(resources.insert().values(
            key=name, title=title, url=None, kind="Exercise", language="English",
            level=level, cost="Free", source="RecruitO", quality=0.72, minutes=minutes))
