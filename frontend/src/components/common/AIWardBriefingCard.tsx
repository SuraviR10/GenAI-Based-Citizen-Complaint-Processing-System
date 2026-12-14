import React, { useEffect, useState, useCallback } from 'react';
import { Sparkles, RefreshCw, AlertTriangle, Compass } from 'lucide-react';
import { api } from '../../lib/api';

export interface AIWardBriefingCardProps {
  area?: string | null;
  role?: 'citizen' | 'corporation' | 'worker';
  language?: string;
  title?: string;
}

export const AIWardBriefingCard: React.FC<AIWardBriefingCardProps> = ({
  area,
  role = 'corporation',
  language = 'English',
  title
}) => {
  const [briefing, setBriefing] = useState<{
    area: string;
    executive_briefing: string;
    top_risks: string[];
    recommended_focus: string;
    total_active: number;
    critical_count: number;
  } | null>(null);
  const [loading, setLoading] = useState(false);

  const loadBriefing = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.generateWardBriefing({ area: area || undefined, role, language });
      setBriefing(res);
    } catch {
      // handled in api.ts fallback
    } finally {
      setLoading(false);
    }
  }, [area, role, language]);

  useEffect(() => {
    loadBriefing();
  }, [loadBriefing]);

  return (
    <div
      style={{
        background: 'linear-gradient(135deg, #f0fdfa 0%, #f8fafc 100%)',
        border: '1.5px solid #99f6e4',
        borderRadius: '14px',
        padding: '1.25rem 1.5rem',
        marginBottom: '1.5rem',
        boxShadow: '0 2px 8px rgba(13, 148, 136, 0.06)'
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px', flexWrap: 'wrap', gap: '8px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <div
            style={{
              width: '32px',
              height: '32px',
              borderRadius: '8px',
              backgroundColor: '#0d9488',
              color: '#ffffff',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center'
            }}
          >
            <Sparkles size={16} />
          </div>
          <div>
            <h3 style={{ fontSize: '0.98rem', fontWeight: 800, color: '#0f766e', margin: 0 }}>
              {title || (role === 'corporation' ? 'AI Operations Briefing' : `AI Ward Briefing • ${area || 'Mysuru'}`)}
            </h3>
            <span style={{ fontSize: '0.72rem', color: '#0d9488', fontWeight: 600 }}>
              Live GenAI Synthesis • Grounded in real-time MCC records
            </span>
          </div>
        </div>

        <button
          type="button"
          onClick={loadBriefing}
          disabled={loading}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '5px',
            padding: '5px 10px',
            borderRadius: '8px',
            border: '1px solid #99f6e4',
            backgroundColor: '#ffffff',
            color: '#0f766e',
            fontSize: '0.75rem',
            fontWeight: 700,
            cursor: loading ? 'wait' : 'pointer'
          }}
        >
          <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
          <span>{loading ? 'Refreshing...' : 'Refresh Briefing'}</span>
        </button>
      </div>

      {briefing ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <p style={{ fontSize: '0.9rem', color: '#134e4a', lineHeight: 1.55, margin: 0 }}>
            {briefing.executive_briefing}
          </p>

          {briefing.top_risks && briefing.top_risks.length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
              {briefing.top_risks.map((risk, idx) => (
                <span
                  key={idx}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '5px',
                    fontSize: '0.76rem',
                    fontWeight: 600,
                    color: '#115e59',
                    backgroundColor: '#ffffff',
                    border: '1px solid #ccfbf1',
                    padding: '4px 10px',
                    borderRadius: '9999px'
                  }}
                >
                  <AlertTriangle size={12} color="#d97706" />
                  {risk}
                </span>
              ))}
            </div>
          )}

          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.8rem', color: '#0f766e', fontWeight: 600 }}>
            <Compass size={14} style={{ flexShrink: 0 }} />
            <span>Recommended Focus: {briefing.recommended_focus}</span>
          </div>
        </div>
      ) : (
        <div style={{ fontSize: '0.85rem', color: '#0d9488' }}>
          Generating live GenAI situational briefing...
        </div>
      )}
    </div>
  );
};
