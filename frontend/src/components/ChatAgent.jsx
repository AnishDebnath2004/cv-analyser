import React, { useState, useRef, useEffect } from 'react';
import { Send, Compass, User, HelpCircle, Lock, LogIn } from 'lucide-react';
import { safeFetchJson } from '../utils/apiClient';

export default function ChatAgent({ analysisResult, currentUser, onOpenAuth }) {
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      content: `Hello ${analysisResult?.profile?.full_name || 'there'}! Welcome to your career briefing. Based on your background, your strongest role alignment is ${analysisResult?.suitable_job_profiles?.[0]?.title} (${analysisResult?.suitable_job_profiles?.[0]?.match_score}% compatibility). Whether you'd like advice on interview talking points, key skills to develop next, or tuning your experience for specific positions, feel free to ask anytime.`,
    },
  ]);
  const [input, setInput] = useState('');
  const [isTyping, setIsTyping] = useState(false);
  const [suggestedPrompts, setSuggestedPrompts] = useState([
    'How do I optimize my resume bullet points for ATS scanners?',
    'What portfolio project would bridge my critical skill gaps?',
    'Explain the salary range and demand for my top O*NET match.',
    'What certifications are most valuable for this career path?'
  ]);
  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, isTyping]);

  const handleSend = async (messageText) => {
    const textToSend = messageText || input;
    if (!textToSend.trim() || isTyping) return;

    if (!currentUser) {
      if (onOpenAuth) {
        onOpenAuth('login', 'Please sign in to chat with the Career Advisor.');
      }
      return;
    }

    const userMessage = { role: 'user', content: textToSend };
    setMessages((prev) => [...prev, userMessage]);
    setInput('');
    setIsTyping(true);

    try {
      const data = await safeFetchJson('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: textToSend,
          chat_history: messages.slice(-6),
          analysis_context: analysisResult,
        }),
      }, 'Unable to reach Career Advisor');
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: data.reply },
      ]);
      if (data.suggested_questions && data.suggested_questions.length > 0) {
        setSuggestedPrompts(data.suggested_questions);
      }
    } catch (err) {
      if (err.status === 401 && onOpenAuth) {
        onOpenAuth('login', 'Your session expired. Please sign in to continue chatting.');
      }
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: err.message || 'Sorry, I encountered a temporary error. Please try asking again.',
        },
      ]);
    } finally {
      setIsTyping(false);
    }
  };

  if (!currentUser) {
    return (
      <div className="glass-panel chat-window" style={{ alignItems: 'center', justifyContent: 'center', padding: 32, textAlign: 'center' }}>
        <div className="builder-auth-gate-icon" style={{ marginBottom: 16 }}>
          <Lock size={26} />
        </div>
        <h3 style={{ fontSize: '1.2rem', marginBottom: 8 }}>Sign In Required for Career Advisor Chat</h3>
        <p style={{ color: 'var(--text-secondary)', maxWidth: 440, marginBottom: 20, fontSize: '0.9rem' }}>
          To protect AI advisory resources and personalize your guidance, please sign in or create a free account to chat with the Career Advisor.
        </p>
        {onOpenAuth && (
          <button
            type="button"
            className="btn-primary"
            onClick={() => onOpenAuth('login', 'Sign in to unlock interactive Career Advisor chat.')}
          >
            <LogIn size={16} />
            <span>Sign In or Sign Up</span>
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="glass-panel chat-window">
      <div style={{ padding: '16px 20px', borderBottom: '1px solid var(--border-subtle)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div className="brand-icon-wrapper" style={{ width: 32, height: 32, borderRadius: 8 }}>
            <Compass size={18} />
          </div>
          <div>
            <div style={{ fontWeight: 700, fontSize: '0.95rem' }}>Career Advisor</div>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
              Grounded in industry occupational standards (SOC: {analysisResult?.suitable_job_profiles?.[0]?.soc_code})
            </div>
          </div>
        </div>
        <div className="badge badge-primary">
          <span>Career Advisory</span>
        </div>
      </div>

      <div className="chat-messages">
        {messages.map((m, idx) => (
          <div
            key={idx}
            className={`message-bubble ${m.role === 'user' ? 'message-user' : 'message-assistant'}`}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6, fontSize: '0.75rem', opacity: 0.8 }}>
              {m.role === 'user' ? <User size={13} /> : <Compass size={13} />}
              <span>{m.role === 'user' ? 'You' : 'Career Advisor'}</span>
            </div>
            <div style={{ whiteSpace: 'pre-wrap' }}>{m.content}</div>
          </div>
        ))}

        {isTyping && (
          <div className="message-bubble message-assistant">
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--text-muted)', fontSize: '0.85rem' }}>
              <div className="radar-spinner" style={{ width: 16, height: 16, borderWidth: 2, margin: 0 }}></div>
              <span>Advisor is reviewing and typing...</span>
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {suggestedPrompts.length > 0 && (
        <div className="suggested-prompts">
          <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            <HelpCircle size={13} />
            <span>Suggested:</span>
          </div>
          {suggestedPrompts.map((prompt, i) => (
            <button
              key={i}
              className="prompt-chip"
              onClick={() => handleSend(prompt)}
            >
              {prompt}
            </button>
          ))}
        </div>
      )}

      <form
        className="chat-input-bar"
        onSubmit={(e) => {
          e.preventDefault();
          handleSend();
        }}
      >
        <input
          type="text"
          className="chat-input"
          placeholder="Ask anything about your resume, skill gaps, or interview strategy..."
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
        <button type="submit" className="btn-primary" disabled={!input.trim() || isTyping}>
          <Send size={16} />
        </button>
      </form>
    </div>
  );
}
