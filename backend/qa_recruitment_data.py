"""Windows PostgreSQL 17 + pgvector. Never points pytest at an existing cluster."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--coding-endurance",action="store_true",help="Ten coding rounds on three APIs with psutil memory monitoring")
    parser.add_argument("--coding-cluster",action="store_true",help="Three API instances, 100 candidates, three rounds of real grading")
    parser.add_argument("--coding-load",action="store_true",help="Live Gemini and 100 concurrent synthetic Docker candidates")
    parser.add_argument("--live-coding", action="store_true", help="Opt-in live Gemini, Edge and Docker with temporary accounts")
    parser.add_argument("--coding-browser",action="store_true",help="Full Edge coding workflow using real Docker")
    parser.add_argument("--similarity-browser", action="store_true", help="Built frontend + Edge against temporary API")
    parser.add_argument("--similarity",action="store_true",help="Isolated code similarity and existing results tests")
    parser.add_argument("--schedule-cluster",action="store_true",help="1,000 candidates, 8-member panels and 3 API processes")
    parser.add_argument("--schedule-load",action="store_true",help="100 concurrent candidates across two scheduling servers")
    parser.add_argument("--schedule",action="store_true",help="Interview scheduling in isolated PostgreSQL")
    parser.add_argument("--adaptive-cluster",type=int,choices=range(1,11),help="Hundreds of synthetic candidates across three servers and 900-item banks")
    parser.add_argument("--adaptive-load",action="store_true",help="100 concurrent adaptive candidates")
    parser.add_argument("--adaptive", action="store_true", help="Isolated adaptive assessment HTTP and calibration checks")
    parser.add_argument("--million",action="store_true",help="Test one million synthetic applications")
    parser.add_argument("--live-http",action="store_true",help="Use loopback Uvicorn with --million")
    parser.add_argument("--skill-load", action="store_true", help="Test one million synthetic skill evidence items")
    parser.add_argument("--skill-cluster",type=int,metavar="SECONDS",help="Run 3 skill API processes for 10–3600 seconds")
    parser.add_argument("--roadmap",action="store_true",help="Isolated career roadmap migration and API tests")
    parser.add_argument("--learning",action="store_true",help="Isolated adaptive learning migration, API and concurrency tests")
    parser.add_argument("--resumes",action="store_true",help="Isolated resume workspace and application snapshot tests")
    parser.add_argument("--discovery",action="store_true",help="Isolated job recommendation, search and alert tests")
    parser.add_argument("--hiring",action="store_true",help="Isolated talent discovery, hiring workflow, interview and offer tests")
    parser.add_argument("--hiring-bench",action="store_true",help="With --hiring: retrieval evaluation and scale measurements instead of the tests")
    parser.add_argument("--execution",action="store_true",help="Isolated execution jobs, workers, failure injection and recovery tests")
    parser.add_argument("--execution-bench",action="store_true",help="Load measurements with real Docker grading. BENCH_PARTS and BENCH_USERS select parts")
    parser.add_argument("--projects",action="store_true",help="Isolated project mentor and repository evidence tests")
    args = parser.parse_args()
    args.adaptive_load = args.adaptive_load or bool(args.adaptive_cluster)
    args.adaptive = args.adaptive or args.adaptive_load
    args.coding_cluster = args.coding_cluster or args.coding_endurance
    args.coding_load = args.coding_load or args.coding_cluster
    args.live_coding = args.live_coding or args.coding_load
    args.coding_browser = args.coding_browser or args.live_coding
    args.similarity_browser = args.similarity_browser or args.coding_browser
    args.similarity = args.similarity or args.similarity_browser
    args.schedule_load = args.schedule_load or args.schedule_cluster
    args.schedule = args.schedule or args.schedule_load
    if args.learning+args.roadmap+args.projects+args.resumes+args.discovery+args.hiring+args.execution+args.execution_bench>1:
        parser.error("Run --learning, --roadmap, --projects, --resumes, --discovery, --hiring and --execution separately")
    if args.schedule and (args.adaptive or args.million or args.live_http or args.skill_load or args.skill_cluster is not None):
        parser.error("Run --schedule separately")
    if args.adaptive and (args.million or args.live_http or args.skill_load or args.skill_cluster is not None):
        parser.error("Run --adaptive separately")
    if args.skill_cluster is not None:
        if not 10 <= args.skill_cluster <= 3600:
            parser.error("Choose 10–3600 seconds")
        args.skill_load = True
    if args.skill_load and (args.live_http or args.million):
        parser.error("--skill-load runs separately from ETL")
    if args.live_http and not args.million:
        parser.error("--live-http requires --million")
    tools = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PostgreSQL/17/bin"
    with TemporaryDirectory() as directory:
        root = Path(directory)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
        password = secrets.token_hex(24)
        pwfile = root / "pw"
        pwfile.write_text(password,encoding="ascii")

        def pg(command,*args):
            subprocess.run([tools/(command+".exe"), "-D", root/"data", *args],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        pg("initdb","-U","testonly","-A","scram-sha-256","--pwfile="+str(pwfile),
           "-E","UTF8","--locale=C")
        pg("pg_ctl","-l",root/"log","-o",f"-h 127.0.0.1 -p {port}","-w","start")
        try:
            env = dict(os.environ,
                DATABASE_URL=f"postgresql://testonly:{password}@127.0.0.1:{port}/postgres",
                SECRET_KEY=secrets.token_hex(40), ML_TEMP_PG="isolated",
                RECRUITO_ML_WORKER="off",RECRUITO_ML_EMAIL="off",SMTP_HOST="127.0.0.1",
                EMAIL_ADDRESS="",EMAIL_PASSWORD="",GEMINI_API_KEY="",HF_HUB_OFFLINE="1",
                PYTHONDONTWRITEBYTECODE="1",PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
            env["RECRUITO_QA_MILLION"] = "1" if args.million else "0"
            env["RECRUITO_QA_HTTP"] = "1" if args.live_http else "0"
            env["SKILL_CLUSTER_SECONDS"] = str(args.skill_cluster or 0)
            env["SKILL_LOAD"] = "isolated" if args.skill_load else "off"
            test_file = "tests/test_skill_load.py" if args.skill_load else "tests/test_recruitment_data.py"
            if args.adaptive:
                env["IRT_TEMP_PG"] = "isolated"
                env["IRT_BATCHES"] = str(args.adaptive_cluster or 0)
                env["LOCALAPPDATA"] = str(root)
                test_file = "tests/test_adaptive_load.py" if args.adaptive_load else "tests/test_adaptive_irt.py"
            if args.schedule:
                env["SCHEDULE_TEMP_PG"]="isolated"
                env["SCHEDULE_CLUSTER"]="1" if args.schedule_cluster else "0"
                env["LOCALAPPDATA"]=str(root)
                test_file="tests/test_schedule_load.py" if args.schedule_load else "tests/test_schedule.py"
            if args.similarity:
                env["SIM_TEMP_PG"]="isolated"
                if args.coding_browser:
                    env["RECRUITO_EXECUTION"]="off"          # This journey checks the synchronous contract. --execution checks the jobs.
                    env.update(SIM_DOCKER="1", CODE_RUNNER_AUTO_BUILD="0", CODE_RUNNER_IMAGE="recruito-code-runner:latest")
                if args.similarity_browser:
                    env.update(SIM_BROWSER="1", CORS_ORIGINS="http://127.0.0.1:5173")
            if args.live_coding:
                env["SIM_LOAD"]="100" if args.coding_load else "6"
                env["SIM_CLUSTER"]="1" if args.coding_cluster else "0"
                env["SIM_ENDURANCE"]="1" if args.coding_endurance else "0"
                from dotenv import dotenv_values
                settings = dotenv_values(Path(os.environ.get("RECRUITO_QA_GEMINI_FILE",Path(__file__).with_name(".env"))))
                for field in ("GEMINI_API_KEY","GEMINI_MODEL"):
                    if not settings.get(field):
                        parser.error("Missing " + field)
                    env[field] = settings[field]
                env["PYTHONPATH"] = os.pathsep.join([str(Path(__file__).parent),env.get("PYTHONPATH","")])
                return subprocess.run([sys.executable,"-B","-u","tests/live_coding_qa.py"],
                    env=env,cwd=Path(__file__).parent,stderr=subprocess.DEVNULL).returncode
            if args.roadmap:
                env["ROADMAP_TEST"]="isolated"
                test_file="tests/test_roadmap.py"
            if args.learning:
                env["LEARNING_TEST"]="isolated"
                test_file="tests/test_adaptive_learning.py"
            if args.projects:
                env["PROJECTS_TEST"]="isolated"
                test_file="tests/test_projects.py"
            if args.resumes:
                env["RESUMES_TEST"]="isolated"
                test_file="tests/test_resume_workspace.py"
            if args.discovery:
                env["DISCOVERY_TEST"]="isolated"
                test_file="tests/test_job_discovery.py"
            if args.hiring:
                env["HIRING_TEST"]="isolated"
                test_file="tests/bench_hiring.py" if args.hiring_bench else "tests/test_hiring.py"
            if args.execution_bench:
                env.update(BENCH_DIR=str(root),CODE_RUNNER_AUTO_BUILD="0")
                return subprocess.run([sys.executable,"-B","-u","tests/bench_execution.py"],
                    env=dict(env,PYTHONPATH=str(Path(__file__).parent)),cwd=Path(__file__).parent).returncode
            if args.execution:
                env.update(EXECUTION_TEST="isolated",CODE_RUNNER_AUTO_BUILD="0")
                test_file="tests/test_execution.py"
            result = subprocess.run([sys.executable,"-B","-m","pytest","-s","-q","--tb=line",
                "-p","no:cacheprovider","--disable-warnings",*(["tests/test_code_similarity.py","tests/test_company_assessment_results.py"] if args.similarity else [test_file,"tests/test_skill_gap.py","tests/test_skill_verification.py"] if args.roadmap else ["tests/test_adaptive_algorithms.py","tests/test_learning_resources.py",test_file] if args.learning else [test_file])],
                env=env,cwd=Path(__file__).parent,capture_output=True)
            for line in result.stdout.decode(errors="replace").splitlines():
                if args.roadmap and ("ROADMAP" in line or " passed" in line or "failed" in line or "test_roadmap.py:" in line or line.startswith(("FAILED ","ERROR "))):
                    print(line[:180])
                elif args.resumes and ("RESUMES" in line or " passed" in line or "failed" in line or "test_resume_workspace.py:" in line or line.startswith(("FAILED ","ERROR "))):
                    print(line[:600])
                elif args.discovery and ("DISCOVERY" in line or " passed" in line or "failed" in line or "test_job_discovery.py:" in line or line.startswith(("FAILED ","ERROR "))):
                    print(line[:600])
                elif args.hiring and ("HIRING" in line or " passed" in line or "failed" in line or "test_hiring.py:" in line or "bench_hiring.py:" in line or line.startswith(("FAILED ","ERROR ","E  "))):
                    print(line[:900])
                elif args.execution and ("EXEC" in line or " passed" in line or "failed" in line or "test_execution" in line or line.startswith(("FAILED ","ERROR ","E  "))):
                    print(line[:700])
                elif args.projects and ("PROJECTS" in line or " passed" in line or "failed" in line or "test_projects.py:" in line or line.startswith(("FAILED ","ERROR "))):
                    print(line[:600])
                elif args.learning and ("LEARNING" in line or " passed" in line or "failed" in line or "test_adaptive_" in line):
                    print(line[:180])
                elif args.similarity and ("SIM " in line or " passed" in line or " failed" in line or
                        "test_code_similarity.py:" in line or "similarity_browser.py:" in line or line.startswith(("FAILED ", "ERROR "))):
                    print(line[:160])
                elif args.schedule and ("SCHED " in line or " passed" in line or " failed" in line
                        or "test_schedule_load.py:" in line or "test_schedule.py:" in line or line.startswith(("FAILED ","ERROR "))):
                    print(line.split("Error:")[0][:145])
                elif args.adaptive and ("IRT " in line or " passed" in line or " failed" in line or
                                      "test_adaptive_irt.py:" in line or "test_adaptive_load.py:" in line or line.startswith(("FAILED ","ERROR "))):
                    print(line.split("Error:")[0][:155])
                elif line.startswith(("SKILL ","ETL ","1 passed","1 failed","1 error")):
                    print(line)
                elif "test_recruitment_data.py:" in line or "test_skill_load.py:" in line:
                    print(line.split(": ")[0][:90])
            return result.returncode
        finally:
            pg("pg_ctl","-m","fast","-w","stop")


if __name__ == "__main__":
    sys.exit(main())
