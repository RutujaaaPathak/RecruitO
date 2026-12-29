/* The privacy page. Every sentence describes what the code does today, so change it together with the code. */
export const updated = "30 December 2026";

/** Set on the server as CONTACT_EMAIL, see DEPLOYMENT.md. */
export const contact = (import.meta.env.VITE_CONTACT_EMAIL ?? "").trim();

export const short = [
  "We use your data to run RecruitO. We do not sell it and we do not show ads.",
  "Companies see what you send them when you apply. Others can only find you if you turn that on.",
  "An outside AI service helps with some features. Your resume goes to it only when you tick a box for it.",
  "Interview audio becomes text on our own server and is not kept. Camera video stays in your browser.",
];

export type Section = { id: string; title: string; text?: string; points?: [string, string][]; after?: string };

export const sections: Section[] = [
  { id: "collect", title: "What we keep", text: "Only what you enter, upload or create while using RecruitO:", points: [
    ["Account", "Your name, email address, phone number and role. Your password is stored in a scrambled form that we cannot read."],
    ["Profile and resumes", "Your skills, the resume files you upload, the text read from them, and the versions you make."],
    ["Applications", "The jobs you applied to, the resume you sent, match scores, messages, interviews and offers."],
    ["Tests", "Your answers, your code, and the results."],
    ["Interviews", "The written text of your spoken answers, with scores and feedback."],
    ["Learning", "Your goals, practice results, projects and conversations with the assistant."],
    ["Companies", "Company details, jobs, team members, notes, scorecards and offers."],
  ], after: "Your network address is used to limit repeated sign-in attempts, and it can appear in technical logs that are overwritten over time." },
  { id: "recordings", title: "Camera and microphone", text: "Your browser asks before it turns them on. They are used only while you record an answer.", points: [
    ["Sound", "It is sent to our server, turned into text there, and then discarded."],
    ["Video", "It stays in your browser so that you can watch your answer. It is not uploaded."],
  ] },
  { id: "people", title: "Who can see your data", points: [
    ["Companies you apply to", "Your name, your application and its results. They also see your contact details, skills and resume insights unless you turn off “Share profile details” in Settings."],
    ["Other companies", "Nothing, unless you make your profile discoverable. You choose what it shows. Your email address and phone number stay hidden until you agree to share them with a company."],
    ["Administrators of RecruitO", "Accounts, companies, jobs and applications, to run the platform and solve problems."],
  ] },
  { id: "ai", title: "The outside AI service", text: "Some features use an AI service run by another company. It receives only the following.", points: [
    ["Practice questions", "The skills, topics and level you choose, or the job posting. Not your name or resume."],
    ["Spoken interview answers", "The question and the text of your answer, to score it. We first remove your name, email address, phone number, links and the company's name. This is automatic and can miss something, so do not say private details in an answer."],
    ["The assistant", "Only the general topic. The question you type and your records are not sent."],
    ["Only if you allow it", "Resume text for rewording or career advice, a job description you paste, a job search sentence, project work and your study progress. Each of these has its own choice, and it is off at first."],
    ["Companies", "Topics and job details entered to generate test questions, and questions to the hiring assistant if the company allows it."],
  ], after: "The AI service handles this text under its own terms. Match scores and AI feedback are aids. A score is not the chance of being hired, and people at the company make the decision." },
  { id: "services", title: "Other services", points: [
    ["Email", "An email provider delivers verification codes, password resets and the updates you turn on."],
    ["GitHub", "If you link public repositories, we read them. We never change them."],
    ["YouTube", "We may search it for a learning topic, without saying who asked. If you open a video, YouTube's own rules apply."],
  ] },
  { id: "browser", title: "What your browser remembers", text: "RecruitO stores your sign-in, your theme, unfinished answers and the open conversation in your browser. There are no advertising or tracking cookies. Signing out removes the sign-in." },
  { id: "time", title: "How long we keep it", points: [
    ["While your account is open", "Your data stays so that you can use it. Results of practice code runs are removed after about a day."],
    ["After you delete your account", "We remove your name, contact details, password, skills, resume versions, projects, linked repositories and job alerts. Your applications, uploaded resume files, messages, interviews and test records stay on record, and companies no longer see your profile details."],
    ["Backups", "Deleted data can remain in backups until those are replaced, normally after about two weeks."],
  ] },
  { id: "choices", title: "Your choices", points: [
    ["See and correct", "Change your details in Profile, Resume and Settings."],
    ["Share less", "Turn off “Share profile details” in Settings, or stop being discoverable."],
    ["Delete", "Delete your account in Settings. For safety, this needs two-factor authentication."],
    ["Ask us", "Write to us for a copy of your data, a correction, or the removal of records that stay after deletion."],
  ] },
  { id: "safety", title: "How we protect it", text: "The website uses an encrypted connection, each role sees only its own area, and code from tests runs in a closed-off space. You can add two-factor authentication in Settings. No system is perfectly safe, so use a password that you use nowhere else." },
  { id: "changes", title: "Changes to this page", text: "When the way we handle data changes, we update this page and the date at the top." },
];
