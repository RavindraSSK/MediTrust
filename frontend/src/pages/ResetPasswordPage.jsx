import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { resetPassword } from "../api/endpoints.js";
import AuthShell from "../components/AuthShell.jsx";
import FormMessage from "../components/FormMessage.jsx";
import PasswordField from "../components/PasswordField.jsx";
import PasswordRulesList from "../components/PasswordRulesList.jsx";
import { getPasswordValidationMessage, isPasswordValid } from "../lib/passwordRules.js";
import { useAuth } from "../auth/AuthContext.jsx";

export default function ResetPasswordPage({ email, resetToken, onFinish }) {
  const navigate = useNavigate();
  const { logout } = useAuth();
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (busy || !resetToken) return;
    setMessage("");
    if (newPassword !== confirmPassword) {
      setMessage("Passwords do not match.");
      return;
    }
    if (!isPasswordValid(newPassword)) {
      setMessage(getPasswordValidationMessage(newPassword));
      return;
    }
    setBusy(true);
    try {
      const result = await resetPassword(email, newPassword, resetToken);
      if (!result.ok) {
        onFinish("Reset unsuccessful. Request a fresh code and try again.");
        return;
      }
      onFinish();
      logout();
      window.alert("Password updated. Sign in again.");
      navigate("/login", { replace: true });
    } catch {
      onFinish("The reset could not be confirmed. Try signing in or request a new code.");
    }
  };

  return (
    <AuthShell title="Reset Password" subtitle="Email verified. Set your new password in this tab.">
      <form id="resetPasswordForm" className="login-form" noValidate onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="email">Work email</label>
          <div className="input-wrap">
            <input type="email" id="email" autoComplete="username" value={email} readOnly />
          </div>
        </div>
        <PasswordField id="newPassword" label="New Password" placeholder="8 to 64 characters" value={newPassword} onChange={setNewPassword} autoComplete="new-password">
          <PasswordRulesList password={newPassword} />
        </PasswordField>
        <PasswordField id="confirmPassword" label="Confirm New Password" placeholder="Re-enter new password" value={confirmPassword} onChange={setConfirmPassword} autoComplete="new-password" />
        <FormMessage id="resetPasswordMessage" text={message} />
        <button type="submit" className="signin-btn" disabled={busy}>
          {busy ? "Resetting..." : "Reset Password"}
        </button>
      </form>
      <div className="section-line" />
      <div className="secondary-row">
        <p>
          Cancel reset and{" "}
          <Link to="/login" className="text-link strong-link">
            sign in
          </Link>
        </p>
      </div>
    </AuthShell>
  );
}
