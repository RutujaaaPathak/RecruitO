import { useState, type ComponentProps } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { cn } from "@/lib/utils";
import { AuthPage } from "../../components/public";
import { Notice } from "../../components/system";
import { button, field, label } from "../../components/system/styles";
import { useAuthStore } from "../../store/AuthStore";
import { api } from "../../lib/api";

type Role = "user" | "company";

function Field({ name, hint, set, ...input }: { name: string; hint?: string; set: (value: string) => void } & Omit<ComponentProps<"input">, "name">) {
  return <label className="block"><span className={label}>{name}</span>
    <input {...input} onChange={(e) => set(e.target.value)} className={field} />
    {hint && <span className="mt-1.5 block text-xs text-faint">{hint}</span>}
  </label>;
}

export default function Signup() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const login = useAuthStore((state) => state.login);
  const [role, setRole] = useState<Role>(params.get("role") === "company" ? "company" : "user");

  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [fullName, setFullName] = useState("");

  const [companyName, setCompanyName] = useState("");
  const [website, setWebsite] = useState("");
  const [registrationNumber, setRegistrationNumber] = useState("");
  const [industry, setIndustry] = useState("");

  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [loading, setLoading] = useState(false);

  const isCandidate = role === "user";

  const isFreeEmail = (email: string) => {
    return /@(gmail|yahoo|outlook|hotmail)\.com$/i.test(email);
  };

  const handleEmailChange = (value: string) => {
    setEmail(value);
    if (otpSent) {
      // A code is bound to the email it was sent to; require a fresh OTP.
      setOtpSent(false);
      setOtp("");
      setSuccess("");
    }
  };

  const switchRole = (next: Role) => {
    setRole(next);
    setOtp("");
    setOtpSent(false);
    setSuccess("");
    setError("");
  };

  const sendVerificationCode = async () => {
    setError("");
    setSuccess("");
    setLoading(true);
    try {
      await api.post("/send-otp", { email });
      setOtpSent(true);
      setSuccess(
        `Verification code sent to ${email}. Check your inbox and enter the 6-digit code below.`
      );
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Failed to send verification code. Please try again."
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSuccess("");

    if (!email || !phone || !password || !confirmPassword) {
      setError("All required fields must be filled");
      return;
    }

    if (password !== confirmPassword) {
      setError("Passwords do not match");
      return;
    }

    if (password.length < 6) {
      setError("Password must be at least 6 characters");
      return;
    }

    if (isCandidate) {
      if (!fullName) {
        setError("Please complete all candidate fields");
        return;
      }
    }

    if (role === "company") {
      if (!companyName || !website || !registrationNumber || !industry) {
        setError("All company fields are required");
        return;
      }

      if (isFreeEmail(email)) {
        setError("Use official company email (no Gmail/Yahoo)");
        return;
      }
    }

    // Candidate signup requires OTP verification: send the code first, then
    // block submission until a code has actually been provided.
    if (isCandidate && !otpSent) {
      await sendVerificationCode();
      return;
    }

    if (isCandidate && (!otp || otp.trim().length !== 6)) {
      setError("Enter the 6-digit verification code sent to your email.");
      return;
    }

    setLoading(true);
    try {
      await api.post("/signup", {
        name: isCandidate ? fullName : companyName,
        email,
        phone,
        password,
        role,
        otp: isCandidate ? otp.trim() : "",
      });

      // Auto-login after successful signup
      try {
        const loginData = await api.post<{
          access_token: string;
          role: string;
          name: string;
        }>("/login", { email, password });

        login(loginData.access_token, loginData.role as "admin" | "company" | "user", loginData.name, email);

        if (role === "company" && loginData.access_token) {
          await api
            .post("/companies", {
              name: companyName,
              website,
              registration_number: registrationNumber,
              industry,
            })
            .catch(() => {});
        }
      } catch {
        // Token issuance failure is non-fatal
      }

      setSuccess("Account created successfully. Redirecting...");

      if (isCandidate) {
        navigate("/dashboard");
      } else {
        navigate("/company/dashboard");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Server error. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthPage tab="Create account" title="Create your account" side={isCandidate ? "candidate" : "company"}
      text={isCandidate ? "Find jobs that fit your skills." : "Post jobs and review applicants with your team."}
      caption={isCandidate ? "Every application, from the first look to the offer." : "Your jobs, applicants and what needs attention."}>
      <form onSubmit={handleSubmit} className="mt-8 space-y-5">
        <fieldset>
          <legend className={label}>I am a</legend>
          <div className="grid grid-cols-2 gap-2">
            {([["user", "Candidate"], ["company", "Company"]] as const).map(([value, name]) => (
              <label key={value} className={cn(button.secondary, "cursor-pointer has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand-ink", role === value && "border-brand bg-brand-tint text-brand-ink hover:bg-brand-tint")}>
                <input type="radio" name="role" className="sr-only" checked={role === value} disabled={loading} onChange={() => switchRole(value)} />{name}
              </label>
            ))}
          </div>
        </fieldset>

        {isCandidate ? <>
          <Field name="Full name" autoComplete="name" value={fullName} set={setFullName} />
          <Field name="Email" type="email" autoComplete="email" value={email} set={handleEmailChange} />
        </> : <>
          <Field name="Company name" autoComplete="organization" value={companyName} set={setCompanyName} />
          <Field name="Official company email" hint="No Gmail, Yahoo, Outlook or Hotmail address" type="email" autoComplete="email" value={email} set={handleEmailChange} />
          <Field name="Company website" inputMode="url" autoComplete="url" value={website} set={setWebsite} />
          <div className="grid gap-5 sm:grid-cols-2">
            <Field name="Registration number" value={registrationNumber} set={setRegistrationNumber} />
            <Field name="Industry" value={industry} set={setIndustry} />
          </div>
        </>}
        <Field name="Phone number" type="tel" autoComplete="tel" value={phone} set={setPhone} />
        <div className="grid gap-5 sm:grid-cols-2">
          <Field name="Password" hint="At least 6 characters" type="password" autoComplete="new-password" value={password} set={setPassword} />
          <Field name="Confirm password" type="password" autoComplete="new-password" value={confirmPassword} set={setConfirmPassword} />
        </div>

        {success && <Notice tone="good">{success}</Notice>}
        {isCandidate && otpSent && (
          <div className="space-y-3">
            <Field name="Verification code" hint="6 digits, from the email" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
              value={otp} set={(value) => setOtp(value.replace(/\D/g, ""))} />
            <button type="button" onClick={sendVerificationCode} disabled={loading} className={button.text}>Resend code</button>
          </div>
        )}
        {error && <Notice tone="bad">{error}</Notice>}

        <button type="submit" disabled={loading} className={button.primary + " w-full"}>
          {loading
            ? isCandidate && !otpSent
              ? "Sending code..."
              : "Creating account..."
            : isCandidate && !otpSent
            ? "Send verification code"
            : "Create account"}
        </button>
      </form>
      <p className="mt-4 text-sm text-soft">Read <Link to="/privacy" target="_blank" className={button.text}>how we handle your data</Link> before you sign up. It opens in a new tab.</p>
      <p className="mt-8 text-sm text-soft">Already have an account? <Link to="/signin" className={button.text}>Sign in</Link></p>
    </AuthPage>
  );
}
