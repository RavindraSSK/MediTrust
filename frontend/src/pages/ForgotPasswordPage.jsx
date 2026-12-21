import { useState } from "react";
import { Link } from "react-router-dom";

import { requestPasswordReset, verifyResetCode } from "../api/endpoints.js";
import AuthShell from "../components/AuthShell.jsx";
import FormMessage from "../components/FormMessage.jsx";
import ResetPasswordPage from "./ResetPasswordPage.jsx";

export default function ForgotPasswordPage({ codeOnly = false }) {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  const [resetToken, setResetToken] = useState("");
  const target = email.trim().toLowerCase();
  const enteringCode = codeOnly || sent;

  function restart(error = "") {
    setResetToken("");
    setSent(false);
    setEmail("");
    setCode("");
    setMessage(error ? { text: error, tone: "error" } : null);
  }

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setMessage(null);
    try {
      if (!enteringCode) {
        await requestPasswordReset(target);
        setSent(true);
        setMessage({
          text: "If this account is eligible, a six-digit code will arrive by email. Use the latest code.",
          tone: "info",
        });
        return;
      }
      const result = await verifyResetCode(target, code);
      setCode("");
      if (!result.ok || typeof result.reset_token !== "string" || !result.reset_token.trim()) {
        setMessage({ text: "Invalid or expired code. Check your email or request another code.", tone: "error" });
        return;
      }
      setResetToken(result.reset_token);
    } catch {
      setCode("");
      setMessage({
        text: enteringCode ? "Could not verify the code. Try again or request another code." : "Could not request a code. Try again later.",
        tone: "error",
      });
    } finally {
      setBusy(false);
    }
  }

  // Keep the one-time grant in this component only. Leaving the route discards it.
  if (resetToken) return <ResetPasswordPage email={target} resetToken={resetToken} onFinish={restart} />;

  return (
    <AuthShell title="Recover account" subtitle={enteringCode ? "Verify your work email with the latest code." : "Request a six-digit verification code."}>
      <form id="forgotPasswordForm" className="login-form" onSubmit={submit}>
        <div className="field">
          <label htmlFor="email">Work email</label>
          <div className="input-wrap">
            <input type="email" id="email" autoComplete="username" value={email} readOnly={sent || busy}
              onChange={(event) => setEmail(event.target.value)} required />
          </div>
        </div>
        {enteringCode && (
          <div className="field">
            <label htmlFor="code">Six-digit verification code</label>
            <div className="input-wrap">
              <input type="text" id="code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6}
                autoComplete="one-time-code" value={code} readOnly={busy} required
                onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))} />
            </div>
          </div>
        )}
        <FormMessage id="forgotPasswordMessage" text={message?.text || ""} tone={message?.tone} />
        <button id={enteringCode ? "verifyResetCodeBtn" : "sendResetCodeBtn"} type="submit" className="signin-btn" disabled={busy}>
          {busy ? "Please wait…" : enteringCode ? "Verify code" : "Send reset code"}
        </button>
        {sent && <button type="button" className="secondary-btn" disabled={busy} onClick={() => restart()}>Request another code or change email</button>}
      </form>
      <div className="section-line" />
      <div className="secondary-row">
        {codeOnly ? <Link to="/forgot-password" className="text-link">Request another code</Link>
          : !sent && <Link to="/reset-password" className="text-link">I already have a code</Link>}
        <p><Link to="/login" className="text-link">Back to sign in</Link></p>
      </div>
    </AuthShell>
  );
}
