"""A second, independent evaluation split. It was written, and its hash recorded in JOB_RECOMMENDATIONS.md,
before the engine was changed to improve topic relevance, and it was run once after the engine was frozen.
Fields, listings, candidates and wording differ from DEV and HELD in tests/discovery_eval.py.
Synthetic, and by the author of the engine. `python -m tests.discovery_eval --fresh`
"""
JOBS = """
embedded: Firmware Engineer | C, Embedded C, RTOS | Write drivers for sensors in water meters and debug them on real boards. | 1-3 years | Pune | 6-9 LPA | Full-time
embedded: Embedded Systems Intern | C, Arduino, Microcontrollers | Help bring up new boards and measure power use. | | Pune | ₹12,000 per month | Internship
embedded: IoT Developer | Python, MQTT, Raspberry Pi | Connect field devices to our server and handle lost connections. | 0-2 years | Remote | 5 LPA | Full-time
embedded: Automotive Software Engineer | C++, Embedded C, CAN | Build control software for electric scooters. | 3-6 years | Pune (Hybrid) | 10-15 LPA | Full-time
embedded: Principal Firmware Architect | C, RTOS, C++ | Decide the software structure of a new medical device. | 10+ years | Mumbai | 35 LPA | Full-time
embedded: Board Test Technician | Microcontrollers, C | Run and improve test programs for finished boards. | 0-1 years | Thane | | Contract
marketing: Digital Marketing Executive | Google Ads, SEO, Google Analytics | Plan paid campaigns and report what each lead cost. | 1-3 years | Mumbai | 4-6 LPA | Full-time
marketing: Social Media Intern | Canva, Instagram, Copywriting | Prepare posts and reels for a food brand. | | Remote | ₹8,000 per month | Internship
marketing: Growth Marketer | Google Analytics, SQL, Email Marketing | Run experiments on sign-up pages and measure the outcome. | 2-4 years | Remote | 8-12 LPA | Full-time
marketing: Brand Manager | Brand Strategy, Market Research | Own the yearly plan for two snack brands. | 6-9 years | Mumbai | 18-22 LPA | Full-time
marketing: Performance Marketing Specialist | Google Ads, Facebook Ads, Excel | Spend a monthly budget well across channels. | 1-2 years | Pune (Hybrid) | 5-7 LPA | Full-time
marketing: Campaign Assistant | Excel, Email Marketing | Schedule newsletters and keep contact lists clean. | 0-1 years | Kalyan | | Part-time
people: HR Executive | Recruitment, Excel, Payroll | Screen applicants and look after joining papers. | 1-2 years | Mumbai | 3-5 LPA | Full-time
people: Talent Acquisition Intern | Recruitment, Communication | Search for students and arrange first calls. | | Remote | ₹10,000 per month | Internship
people: Payroll Specialist | Payroll, Excel, Compliance | Prepare salaries for eight hundred staff every month. | 2-4 years | Pune | 5-7 LPA | Full-time
people: HR Business Partner | Employee Relations, Recruitment | Advise managers of three departments. | 7+ years | Mumbai (Hybrid) | 16 LPA | Full-time
people: Campus Recruiter | Recruitment, Event Planning | Visit colleges and run hiring days. | 0-2 years | Pune | 4 LPA | Full-time
games: Unity Developer | Unity, C#, Git | Build levels and enemy behaviour for a mobile puzzle game. | 1-3 years | Remote | 6-10 LPA | Full-time
games: Game Programming Intern | Unity, C# | Fix gameplay bugs and add small features. | | Pune | ₹15,000 per month | Internship
games: Unreal Gameplay Engineer | Unreal Engine, C++ | Implement combat for a console title. | 3-5 years | Remote | 14-20 LPA | Full-time
games: 3D Artist | Blender, Maya | Model props and characters from concept drawings. | 1-3 years | Mumbai | 4-7 LPA | Full-time
games: Technical Artist | Blender, Unity, Shaders | Connect the art team with the programmers. | 2-5 years | Remote | 9 LPA | Contract
games: Augmented Reality Developer | Unity, C#, ARCore | Place furniture in rooms through the phone camera. | 0-2 years | Mumbai (Hybrid) | 7 LPA | Full-time
mechanical: Design Engineer | SolidWorks, AutoCAD, GD&T | Draw plastic parts and check them with the tool maker. | 1-3 years | Pune | 4-6 LPA | Full-time
mechanical: CAD Intern | AutoCAD, SolidWorks | Update drawings after changes on the shop floor. | | Pune | ₹9,000 per month | Internship
mechanical: Simulation Engineer | ANSYS, Finite Element Analysis | Predict where brackets break under load. | 2-5 years | Pune (Hybrid) | 8-11 LPA | Full-time
mechanical: Production Engineer | Lean Manufacturing, Excel | Reduce waste on two assembly lines. | 1-4 years | Thane | 4-5 LPA | Full-time
mechanical: Head of Product Design | SolidWorks, Project Management | Lead twelve engineers building pumps. | 12+ years | Mumbai | 40 LPA | Full-time
support: Customer Support Associate | Communication, Zendesk | Answer questions from shop owners by chat. | 0-1 years | Remote | 3 LPA | Full-time
support: Technical Support Engineer | Linux, SQL, Troubleshooting | Find out why a customer's installation fails. | 1-3 years | Remote | 5-8 LPA | Full-time
support: Help Desk Technician | Windows, Networking, Troubleshooting | Repair laptops and reset access for office staff. | 0-2 years | Mumbai | 3-4 LPA | Full-time
support: Customer Success Manager | Communication, CRM | Help twenty large accounts get value from the product. | 4-6 years | Remote | 12-16 LPA | Full-time
support: Support Intern | Communication, Excel | Sort incoming tickets and write help pages. | | Kalyan | ₹7,000 per month | Internship
rtl: VLSI Design Intern | Verilog, Digital Electronics | Write small blocks and their test benches. | | Remote | ₹20,000 per month | Internship
rtl: RTL Design Engineer | Verilog, SystemVerilog, FPGA | Design interfaces for a network chip. | 2-4 years | Pune | 12-18 LPA | Full-time
rtl: Verification Engineer | SystemVerilog, UVM, Python | Prove that each block behaves as specified. | 1-3 years | Remote | 9-13 LPA | Full-time
sap: ERP Functional Consultant | SAP, Business Analysis | Map stock processes of a factory into the system. | 2-5 years | Pune (Hybrid) | 8-12 LPA | Full-time
sap: Business Process Analyst | Business Analysis, Excel, SQL | Describe how orders travel and where they wait. | 1-3 years | Mumbai | 6-8 LPA | Full-time
sap: ERP Trainee | SAP, Excel | Learn configuration and test changes before release. | 0-1 years | Mumbai | 3 LPA | Full-time
"""
CANDIDATES = [
 dict(field="embedded",near=["rtl"],true="c embedded_c rtos microcontrollers arduino",years=2,prefs=dict(locations=["Pune"],salary=45000),role="Firmware Engineer",skills=["C","Embedded C"],
  resume="EXPERIENCE\nJunior Embedded Engineer | Meter Works | Jan 2024 - Dec 2025\n- Wrote I2C and SPI drivers in C for a temperature logger.\n- Moved a polling loop to FreeRTOS tasks and halved battery drain.\nSKILLS\nC, Embedded C, Git"),
 dict(field="embedded",near=["rtl"],true="arduino python raspberry_pi c",years=0,prefs=dict(employment=["internship"]),role="Embedded Engineer",skills=["Arduino"],
  resume="PROJECTS\nPlant Monitor\n- Read soil sensors with an Arduino and sent values to a Raspberry Pi over MQTT.\nLine Follower\n- Programmed motor control in C.\nEDUCATION\nB.E Electronics | 2023 - 2027"),
 dict(field="marketing",near=[],true="google_ads seo google_analytics excel email_marketing",years=2,prefs=dict(locations=["Mumbai"],modes=["onsite","hybrid"]),role="Digital Marketing Specialist",skills=["SEO","Google Ads"],
  resume="EXPERIENCE\nMarketing Associate | Travel Desk | Jan 2024 - Dec 2025\n- Managed search campaigns in Google Ads and cut the cost per booking by a fifth.\n- Reported weekly traffic from Google Analytics.\nSKILLS\nExcel, Canva"),
 dict(field="marketing",near=["people"],true="canva instagram copywriting",years=0,prefs=dict(modes=["remote"],employment=["internship"]),role="Social Media Manager",skills=["Canva"],
  resume="PROJECTS\nCollege Fest Page\n- Planned forty Instagram posts and drew them in Canva.\nEDUCATION\nBBA Marketing | 2024 - 2027"),
 dict(field="people",near=[],true="recruitment excel communication",years=1,prefs=dict(locations=["Mumbai"]),role="HR Executive",skills=["Recruitment"],
  resume="EXPERIENCE\nRecruitment Assistant | Staffing Firm | Jan 2025 - Dec 2025\n- Called two hundred applicants a week and arranged interviews.\n- Kept candidate status in Excel."),
 dict(field="games",near=[],true="unity c# git blender",years=1,prefs=dict(modes=["remote"]),role="Game Developer",skills=["Unity","C#"],
  resume="EXPERIENCE\nGame Developer | Small Studio | Jan 2025 - Dec 2025\n- Released two mobile games made with Unity and C#.\n- Wrote enemy movement with state machines.\nSKILLS\nGit, Blender"),
 dict(field="games",near=[],true="blender maya",years=2,prefs=dict(),role="3D Artist",skills=["Blender","Maya"],
  resume="EXPERIENCE\nJunior Modeller | Ad Studio | Jan 2024 - Dec 2025\n- Modelled and textured forty product scenes in Blender."),
 dict(field="mechanical",near=[],true="solidworks autocad gd&t",years=0,prefs=dict(locations=["Pune"],employment=["internship","full_time"]),role="Mechanical Design Engineer",skills=["AutoCAD","SolidWorks"],
  resume="PROJECTS\nGo-kart Frame\n- Drew the frame in SolidWorks and checked clearances with the team.\nEDUCATION\nB.E Mechanical Engineering | 2022 - 2026"),
 dict(field="support",near=[],true="linux sql troubleshooting networking windows",years=1,prefs=dict(modes=["remote"],salary=35000),role="Technical Support Engineer",skills=["Linux","Networking"],
  resume="EXPERIENCE\nSupport Technician | Internet Provider | Jan 2025 - Dec 2025\n- Diagnosed failing routers by phone and from Linux logs.\n- Looked up accounts with SQL."),
 dict(field="support",near=["people"],true="communication excel",years=0,prefs=dict(modes=["remote"]),role=None,skills=["Communication"],resume=""),
 dict(field="rtl",near=["embedded"],true="verilog systemverilog digital_electronics python",years=0,prefs=dict(employment=["internship"]),role="VLSI Engineer",skills=["Verilog"],
  resume="PROJECTS\nPipelined Processor\n- Described a five stage processor in Verilog and tested it with SystemVerilog.\nEDUCATION\nM.Tech VLSI | 2025 - 2027"),
 dict(field="sap",near=[],true="business_analysis excel sql",years=2,prefs=dict(locations=["Mumbai"],salary=50000),role="Business Analyst",skills=["Excel","SQL"],
  resume="EXPERIENCE\nOperations Analyst | Courier Company | Jan 2024 - Dec 2025\n- Mapped the returns process and removed two approval steps.\n- Queried delays with SQL and presented them in Excel."),
 dict(field="mechanical",near=[],true="ansys finite_element_analysis solidworks",years=3,prefs=dict(modes=["hybrid","remote"]),role="Simulation Engineer",skills=["ANSYS"],
  resume="EXPERIENCE\nAnalysis Engineer | Crane Maker | Jan 2023 - Dec 2025\n- Ran ANSYS stress studies on hooks and compared them with strain gauge tests."),
 dict(field="marketing",near=[],true="google_analytics sql email_marketing excel",years=3,prefs=dict(modes=["remote"],salary=60000),role=None,skills=["SQL","Google Analytics"],
  resume="EXPERIENCE\nMarketing Analyst | Learning App | Jan 2023 - Dec 2025\n- Tested sign-up pages and measured conversions with SQL.\n- Built weekly email journeys."),
]
