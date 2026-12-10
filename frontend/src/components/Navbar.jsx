import React from 'react';
import {
  Compass,
  LogIn,
  UserPlus,
  LogOut,
  User,
  Settings,
  FileText,
  Edit3
} from 'lucide-react';

export default function Navbar({
  onReset,
  hasResult,
  currentUser,
  onOpenAuth,
  onOpenSettings,
  onOpenBuilder,
  onLogout
}) {
  return (
    <header className="navbar">
      <div className="nav-brand" onClick={onReset} style={{ cursor: 'pointer' }}>
        <div className="brand-icon-wrapper">
          <Compass size={22} />
        </div>
        <div>
          <div className="brand-title">
            Path<span className="gradient-text-accent">Finder</span>
          </div>
          <div className="brand-subtitle">Career Pathways & Skills Benchmark</div>
        </div>
      </div>

      <div className="nav-actions">
        {hasResult && (
          <button className="btn-secondary" onClick={onReset}>
            <FileText size={15} />
            <span>Review Another Resume</span>
          </button>
        )}

        {/* Authentication Actions */}
        {currentUser ? (
          <div className="nav-user-container">
            <button
              type="button"
              className="nav-user-pill nav-user-pill-btn"
              onClick={() => onOpenSettings('account')}
              title={`Signed in as ${currentUser.email} — Click to edit username or reset password`}
            >
              <div className="nav-user-avatar">
                {currentUser.full_name ? currentUser.full_name.charAt(0).toUpperCase() : <User size={14} />}
              </div>
              <span className="nav-user-name">{currentUser.full_name}</span>
              <Edit3 size={12} className="nav-user-edit-icon" />
            </button>

            <button
              type="button"
              className="btn-ghost nav-logout-btn"
              onClick={onLogout}
              title="Sign Out"
            >
              <LogOut size={16} />
              <span>Log Out</span>
            </button>
          </div>
        ) : (
          <div className="nav-auth-buttons">
            <button
              type="button"
              className="btn-ghost nav-login-btn"
              onClick={() => onOpenAuth('login')}
            >
              <LogIn size={15} />
              <span>Log In</span>
            </button>
            <button
              type="button"
              className="btn-primary nav-signup-btn"
              onClick={() => onOpenAuth('signup')}
            >
              <UserPlus size={15} />
              <span>Sign Up</span>
            </button>
          </div>
        )}

        {/* Settings Button */}
        <button
          type="button"
          className="btn-ghost nav-settings-btn"
          onClick={() => onOpenSettings('theme')}
          title="Open Settings (Theme, Account & Password, 2FA & Saved Evaluations)"
        >
          <Settings size={16} />
          <span>Settings</span>
        </button>
      </div>
    </header>
  );
}
