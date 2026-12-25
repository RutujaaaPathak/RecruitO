"""Optional full coding workflow, using the running isolated similarity fixture."""
from playwright.sync_api import expect

PYTHON = """import sys
def solve(data):
    best = 0
    count = 0
    for value in data:
        delta = value - 793
        if delta > 5:
            count += delta * 13
            if count > best:
                best = count
        else:
            count -= 17
    return best + count

values = list(map(int, sys.stdin.read().split()))
print(solve(values[1:]))
"""
JAVA = """import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner in = new Scanner(System.in);
        int n = in.nextInt();
        int best = 0, count = 0;
        for (int i=0; i<n; i++) {
            int delta = in.nextInt() - 793;
            if (delta > 5) {
                count += delta * 13;
                if (count > best) { best = count; }
            } else { count -= 17; }
        }
        System.out.println(best + count);
    }
}
"""
CPP = """#include <iostream>
using namespace std;
int main(){
    int n;
    cin >> n;
    int best = 0, count = 0;
    for (int i=0; i<n; i++) {
        int x;
        cin >> x;
        int delta = x - 793;
        if (delta > 5) {
            count += delta * 13;
            if (count > best) { best = count; }
        } else { count -= 17; }
    }
    cout << best + count << endl;
    return 0;
}
"""
CASES = [(20,"python",PYTHON),(22,"java",JAVA),(24,"cpp",CPP)]


def seed(hashed):
    from app import models as m
    from app.database import SessionLocal, engine
    from app.services.assessment_snapshot import _section_dict, _assessment_dict
    from test_company_assessment_results import _assessment, _section, _coding, _assignment, _user
    assert engine.url.username == "testonly" and engine.url.database == "postgres"
    with SessionLocal.begin() as db:
        exam = _assessment(db,db.query(m.Company).filter_by(user_id=1).one(),
                           title="Docker scoring QA", assessment_type=m.AssessmentTypeEnum.coding)
        sec = _section(db,exam,m.AssessmentSectionTypeEnum.coding)
        q = _coding(db,sec,1,title="Running balance")
        q.question_text = ("Start balance and peak at zero. For each value above 798 add 13 times "
            "the difference from 793 to balance, otherwise subtract 17. Track its maximum "
            "including the initial zero. Print final balance plus maximum.")
        q.supported_languages = ["python","java","cpp"]
        q.input_format = "N followed by N integers"
        q.output_format = "Single integer"
        q.sample_cases = [{"input":"3\n800 790 803\n","expected":"408"}]
        q.hidden_cases = [{"input":"1\n794\n","expected":"-17"},
                          {"input":"2\n803 795\n","expected":"243"}]
        job = db.query(m.Job).one()
        for uid in range(20,26):
            u = _user(db,uid)
            u.password = hashed
            db.add(m.Application(user_id=uid,job_id=job.id))
            assignment = _assignment(db,exam,u,"assigned")
            assignment.paper_snapshot = dict(assessment_id=exam.id,assessment=_assessment_dict(exam),
                                               sections=[_section_dict(sec,[q])],version=1)
        assert not db.query(m.AssessmentAnswer).filter_by(question_id=q.id).count()
        return exam.id, q.id, db.query(m.Notification).filter_by(user_id=1).count()


def check(login, origin, api, fixture, programs=None):
    from app import models as m
    from app.database import SessionLocal
    exam, qid, initial = fixture
    hidden_count = 3 if programs else 2
    for uid, lang, source in programs or CASES:
        for rename in range(2):
            page = login(uid+rename)
            page.on("dialog",lambda dialog:dialog.accept())
            page.set_default_timeout(30000)
            page.goto(origin+"/dashboard/company-assessments")
            def click(name):
                page.get_by_role("button",name=name,exact=True).click()
            click("Start Assessment")
            click("Start Assessment")
            page.locator("#coding-language").select_option(lang)
            editor = page.locator("textarea")
            code = source.replace("best","peak") if rename else source

            def examples(value, expected):
                editor.fill(value)
                with page.expect_response(lambda r:r.url.endswith("/samples") and r.request.method=="POST") as wait:
                    click("Run examples")
                response = wait.value
                print("SIM Docker example",lang,response.status,response.json().get("examples"))
                assert response.status == 200 and response.json() == {"examples":[expected]*(2 if programs else 1)}
                expect(page.get_by_text("Example 1 - "+expected.replace("_"," "),exact=not programs)).to_be_visible(timeout=5000)

            def grade(expected):
                with page.expect_response(lambda r:r.url.endswith("/answers") and r.request.method=="POST") as wait:
                    click("Save & Grade")
                response = wait.value
                assert response.status == 200
                assert not {"results","passed_cases","score","hidden_cases","error_message"} & response.json().keys()
                with SessionLocal() as db:
                    answer = db.query(m.AssessmentAnswer).join(m.AssessmentAssignment).filter(
                        m.AssessmentAssignment.candidate_id==uid+rename,m.AssessmentAnswer.question_id==qid).one()
                    print("SIM Docker grade",lang,answer.status,answer.score,answer.passed_cases,answer.total_cases)
                    assert answer.score == expected and answer.total_cases==hidden_count
                    assert answer.passed_cases == expected*hidden_count//100
                    assert answer.language == lang
            if not programs and uid==20 and not rename:
                # Drop exactly one read-only sample request to verify bounded recovery in the UI.
                page.route("**/samples",lambda route: route.abort("connectionreset"),times=1)
                examples("print(1/0)","runtime_error")
                print("SIM recovered after injected sample connection reset")
                examples("print(-17)","wrong_answer")
                grade(50)
            if not programs and uid==22 and not rename:
                examples("public class Main { this is invalid; }","compile_error")
            examples(code,"passed")
            grade(100)
            expect(page.get_by_text("Answer saved.",exact=False)).to_be_visible()
            with page.expect_response(lambda r:r.url.endswith("/submit") and r.request.method=="POST") as wait:
                click("Submit Assessment")
            assert wait.value.status == 200
            expect(page.get_by_text("Assessment Submitted",exact=False).first).to_be_visible(timeout=7000)
            statuses = page.evaluate("""async ([base,id,q])=>{
                const token = JSON.parse(localStorage.getItem('recruito-auth')).state.token
                const headers={Authorization:'Bearer '+token,'Content-Type':'application/json'}
                const save=await fetch(base+'/me/assessments/'+id+'/answers',{method:'POST',headers,
                  body:JSON.stringify({question_id:q,language:'python',code:'print(0)'})})
                const report=await fetch(base+'/assessments/'+id+'/similarity',{headers})
                return [save.status,report.status]
            }""",[api,exam,qid])
            print("SIM submitted",uid+rename,lang,statuses)
            assert statuses[0] in (400,409) and statuses[1]==403
            page.context.close()

    owner = login(1)
    owner.goto(origin+"/company/assessments/"+str(exam))
    expect(owner.get_by_text("10/10",exact=True)).to_have_count(6)
    owner.get_by_role("button",name="Review submissions").click()
    owner.get_by_role("button",name="Run comparison").click()
    pairs = owner.get_by_label("Submission pair")
    expect(pairs.locator("option")).to_have_count(3)
    for _,lang,_ in programs or CASES:
        label = next(x for x in pairs.locator("option").all_text_contents() if lang in x)
        pairs.select_option(label=label)
        owner.get_by_role("button",name="Compare matched regions").click()
        expect(owner.locator("pre").first).to_be_visible()
        blocks = owner.locator("pre").all_inner_texts()
        assert any("best" in block for block in blocks[::2])
        assert any("peak" in block for block in blocks[1::2])
    owner.reload()
    owner.get_by_role("button",name="Review submissions").click()
    expect(pairs.locator("option")).to_have_count(3)
    owner.context.close()
    with SessionLocal() as db:
        assert db.query(m.AssessmentAssignment).filter_by(assessment_id=exam,status="submitted").count()==6
        answers = db.query(m.AssessmentAnswer).filter_by(question_id=qid).all()
        assert len(answers)==6 and all(a.score==100 and a.status=="passed" for a in answers)
        report = db.query(m.CodeReviewRun).filter_by(assessment_id=exam).one().report
        assert report["matches"]==3 and report["submissions"]==6
        print("SIM pairs",[(p["language"],p["score"]) for p in report["pairs"]])
        alerts = db.query(m.Notification).filter_by(user_id=1).count()-initial
        print("SIM Docker six submissions, three matches, company notifications",alerts)
        assert alerts==6
