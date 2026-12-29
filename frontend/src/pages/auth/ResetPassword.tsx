import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { AuthPage } from "../../components/public";
import { Notice } from "../../components/system";
import { button, field, label } from "../../components/system/styles";
import { api } from "../../lib/api";

/** Asks for the email, then takes the token from that email and the new password. */
export default function ResetPassword() {
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState<string>(location.state?.email ?? "");
  const [step, setStep] = useState<"email" | "token">("email");
  const [token, setToken] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [sent, setSent] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try { await action(); }
    catch (e) { setError(e instanceof Error ? e.message : "Something went wrong. Please try again."); }
    finally { setBusy(false); }
  }
  const send = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const { message } = await api.post<{ message: string }>("/forgot-password", { email });
      setSent(message);
      setStep("token");
    });
  };
  const save = (e: FormEvent) => {
    e.preventDefault();
    if (password.length < 6) return setError("Password must be at least 6 characters");
    if (password !== again) return setError("Passwords do not match");
    void run(async () => {
      await api.post("/reset-password", { token: token.trim(), new_password: password });
      navigate("/signin", { state: { passwordReset: true } });
    });
  };
  const move = (next: "email" | "token") => { setStep(next); setError(""); setSent(""); };

  const failed = error && <Notice tone="bad">{error}</Notice>;
  return <AuthPage tab="Reset password" title="Reset your password" side="candidate" caption="Every application, from the first look to the offer."
    text={step === "email" ? "We will email you a token to set a new one." : "Enter the token from the email and choose a new password."}>
    {step === "email" ? <form onSubmit={send} className="mt-8 space-y-5">
      <label className="block"><span className={label}>Email address</span>
        <input type="email" required autoComplete="email" className={field} value={email} onChange={e => setEmail(e.target.value)} /></label>
      {failed}
      <button type="submit" disabled={busy} className={button.primary + " w-full"}>{busy ? "Sending..." : "Send reset token"}</button>
      <button type="button" className={button.text} onClick={() => move("token")}>I already have a token</button>
    </form> : <form onSubmit={save} className="mt-8 space-y-5">
      {sent && <Notice tone="info">{sent}</Notice>}
      <label className="block"><span className={label}>Reset token</span>
        <input required autoComplete="off" spellCheck={false} className={field} value={token} onChange={e => setToken(e.target.value)} /></label>
      <label className="block"><span className={label}>New password</span>
        <input type="password" required autoComplete="new-password" className={field} value={password} onChange={e => setPassword(e.target.value)} />
        <span className="mt-1.5 block text-xs text-faint">At least 6 characters</span></label>
      <label className="block"><span className={label}>Confirm new password</span>
        <input type="password" required autoComplete="new-password" className={field} value={again} onChange={e => setAgain(e.target.value)} /></label>
      {failed}
      <button type="submit" disabled={busy} className={button.primary + " w-full"}>{busy ? "Saving..." : "Set new password"}</button>
      <button type="button" className={button.text} onClick={() => move("email")}>Send a new token</button>
    </form>}
    <p className="mt-8 text-sm text-soft">Remembered it? <Link to="/signin" className={button.text}>Sign in</Link></p>
  </AuthPage>;
}
