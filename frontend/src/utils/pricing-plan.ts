/* There is no payment system yet. A plan without `soon` can be used today. */
export const pricingPlans = [
  {
    title: "Basic",
    price: "Free",
    features: [
      "Resume upload & analysis",
      "Job match percentage",
      "Basic skill gap analysis",
      "AI chatbot for career guidance",
      "Apply to jobs",
    ],
  },
  {
    title: "Job Seeker Pro",
    price: "Coming soon",
    soon: true,
    features: [
     "Everything in Free",
      "Detailed skill gap analysis",
      "AI-generated skill assessments",
      "Interview performance feedback",
      "Personalized learning resources",
      "Unlimited job applications",
    ],
  },
  {
    title: "Company Plan",
    price: "Coming soon",
    soon: true,
    features: [
       "Post and manage job vacancies",
      "View candidate match percentage",
      "AI-based resume shortlisting",
      "Conduct online interviews",
      "AI-generated interview summary",
      "Application analytics dashboard",
    ],
  },
];
