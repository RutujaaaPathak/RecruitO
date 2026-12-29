import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuthStore } from "../../store/AuthStore";
import { api } from "../../lib/api";
import { AuthPage } from "../../components/public";
import { Notice } from "../../components/system";
import { button, field, label } from "../../components/system/styles";

const SignIn = () => {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  const [second,setSecond] = useState(false);
  const [code,setCode] = useState("");
  const [busy,setBusy] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const [closed] = useState(() => {
    try { return sessionStorage.getItem("recruito.accountClosed")==="1"; }
    catch { return false; }
  });
  useEffect(() => {
    try { sessionStorage.removeItem("recruito.accountClosed"); } catch { /* storage unavailable */ }
  }, []);
  const login = useAuthStore((state) => state.login);

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();

    if (!email || !password) {
      setError("Email and password are required");
      return;
    }

    if (busy) return;
    setBusy(true);
    setError("");

    try {
      const data = await api.post<{
        requires_2fa?: boolean;
        access_token: string;
        role: string;
        name: string;
      }>("/login", { email, password, code:second?code:undefined });
      if (data.requires_2fa) {
        setSecond(true);
        return;
      }
      if (!data.access_token) throw new Error("Sign in again.");

      login(data.access_token, data.role as "admin" | "company" | "user", data.name, email);

      if (data.role === "admin") {
        navigate("/admin");
      } else if (data.role === "company") {
        navigate("/company/dashboard");
      } else {
        navigate("/dashboard");
      }
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "The server could not be reached. Try again in a moment."
      );
    } finally {setBusy(false);}
  };

  return (
    <AuthPage tab="Sign in" title="Welcome back" text="Sign in to your RecruitO account" side="candidate" caption="Every application, from the first look to the offer.">
      {(closed || location.state?.accountDeleted) && (
        <Notice tone="good" className="mt-6">Account deleted. All sessions have been revoked.</Notice>
      )}
      {location.state?.passwordReset && !error && <Notice tone="good" className="mt-6">Password changed. Sign in with the new one.</Notice>}
      <form onSubmit={handleSubmit} className="mt-8 space-y-5">
        <label className="block"><span className={label}>Email address</span>
          <input type="email" autoComplete="username" readOnly={second || busy} value={email} onChange={(e) => setEmail(e.target.value)} className={field} />
        </label>
        <div>
          <div className="flex items-baseline justify-between gap-3">
            <label htmlFor="password" className={label}>Password</label>
            {!second && <Link to="/reset-password" state={{ email }} className={button.text}>Forgot password?</Link>}
          </div>
          <input id="password" type="password" autoComplete="current-password" readOnly={second || busy} value={password} onChange={(e) => setPassword(e.target.value)} className={field} />
        </div>

        {second && <div className="space-y-3">
          <label className="block"><span className={label}>Authenticator or recovery code</span>
            <input autoFocus required autoComplete="one-time-code" value={code} maxLength={32} onChange={e=>setCode(e.target.value)} className={field}/>
          </label>
          <button type="button" disabled={busy} className={button.text} onClick={()=>{
            setSecond(false);setPassword("");setCode("");setError("");
          }}>Use another account</button>
        </div>}

        {error && <Notice tone="bad">{error}</Notice>}
        <button disabled={busy} type="submit" className={button.primary + " w-full"}>
          {busy?"Checking...":second?"Verify and sign in":"Sign in"}
        </button>
      </form>
      <p className="mt-8 text-sm text-soft">Don't have an account? <Link to="/signup" className={button.text}>Sign up</Link></p>
    </AuthPage>
  );
};

export default SignIn;
