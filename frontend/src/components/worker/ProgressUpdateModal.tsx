import React, { useState, useEffect } from 'react';
import {
  X,
  HardHat,
  Camera,
  Send,
  AlertCircle,
  CheckCircle2
} from 'lucide-react';
import { WorkerTask } from '../../lib/types';
import { api } from '../../lib/api';
import { Button } from '../common/Button';

export interface ProgressUpdateModalProps {
  isOpen: boolean;
  task: WorkerTask | null;
  mode: 'inspection' | 'progress' | 'complete';
  workerId: string;
  onClose: () => void;
  onUpdateSubmitted: (result: any) => void;
}

const DEFAULT_NOTES: Record<'inspection' | 'progress' | 'complete', string> = {
  inspection: 'Site inspected and safety check completed.',
  progress: 'Repair work underway on site.',
  complete: 'Issue resolved and verified on site.'
};

export const ProgressUpdateModal: React.FC<ProgressUpdateModalProps> = ({
  isOpen,
  task,
  mode,
  workerId,
  onClose,
  onUpdateSubmitted
}) => {
  const [description, setDescription] = useState<string>(DEFAULT_NOTES[mode]);
  const [photoUrl, setPhotoUrl] = useState<string>('');
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (isOpen) {
      setDescription(DEFAULT_NOTES[mode]);
      setPhotoUrl('');
      setError(null);
    }
  }, [isOpen, mode, task?.id]);

  if (!isOpen || !task) return null;

  const titleText =
    mode === 'inspection' ? 'Site Inspection Note' :
    mode === 'complete' ? 'Mark Task Completed' : 'Add Progress Note';

  const handleSubmit = async () => {
    const notesText = description.trim() || DEFAULT_NOTES[mode];
    const targetId = task.issue_id || task.id;

    setIsSubmitting(true);
    setError(null);

    try {
      let res;
      if (mode === 'inspection') {
        res = await api.startInspection(targetId, {
          worker_id: workerId,
          notes: notesText,
          evidence_url: photoUrl.trim() || undefined
        });
      } else if (mode === 'complete') {
        res = await api.markTaskComplete(targetId, {
          worker_id: workerId,
          completion_notes: notesText,
          evidence_url: photoUrl.trim() || undefined
        });
      } else {
        res = await api.submitProgressUpdate(targetId, {
          worker_id: workerId,
          description: notesText,
          update_type: 'progress',
          evidence_url: photoUrl.trim() || undefined
        });
      }

      onUpdateSubmitted(res);
      onClose();
    } catch (err: any) {
      setError(err.message || 'Submission failed. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      style={{
        position: 'fixed',
        top: 0,
        left: 0,
        right: 0,
        bottom: 0,
        backgroundColor: 'rgba(15, 23, 42, 0.65)',
        backdropFilter: 'blur(4px)',
        zIndex: 1000,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '1rem'
      }}
      onClick={onClose}
    >
      <div
        style={{
          backgroundColor: '#ffffff',
          borderRadius: '16px',
          maxWidth: '540px',
          width: '100%',
          maxHeight: '90vh',
          display: 'flex',
          flexDirection: 'column',
          boxShadow: '0 20px 25px -5px rgba(0, 0, 0, 0.2)',
          overflow: 'hidden'
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div
          style={{
            padding: '1.25rem 1.5rem',
            borderBottom: '1px solid #e2e8f0',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            backgroundColor: '#0f172a',
            color: '#ffffff'
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <div
              style={{
                width: '36px',
                height: '36px',
                borderRadius: '8px',
                backgroundColor: 'rgba(234, 179, 8, 0.2)',
                border: '1px solid #eab308',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#eab308'
              }}
            >
              <HardHat size={20} />
            </div>
            <div>
              <h3 style={{ fontSize: '1.05rem', fontWeight: 800, margin: 0, color: '#ffffff' }}>
                {titleText}
              </h3>
              <p style={{ fontSize: '0.75rem', color: '#94a3b8', margin: 0 }}>
                {task.title}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            style={{
              background: 'transparent',
              border: 'none',
              color: '#94a3b8',
              cursor: 'pointer',
              padding: '4px'
            }}
          >
            <X size={20} />
          </button>
        </div>

        {/* Body */}
        <div style={{ padding: '1.5rem', overflowY: 'auto', flex: 1 }}>
          {error && (
            <div
              style={{
                backgroundColor: '#fef2f2',
                border: '1px solid #fecaca',
                color: '#b91c1c',
                padding: '10px 14px',
                borderRadius: '8px',
                fontSize: '0.85rem',
                marginBottom: '1rem',
                display: 'flex',
                alignItems: 'center',
                gap: '8px'
              }}
            >
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          )}

          {/* Notes textarea */}
          <div style={{ marginBottom: '1rem' }}>
            <label style={{ display: 'block', fontSize: '0.82rem', fontWeight: 700, color: '#334155', marginBottom: '6px' }}>
              Work Notes:
            </label>
            <textarea
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Add short note about the work done on site..."
              style={{
                width: '100%',
                padding: '10px 12px',
                borderRadius: '8px',
                border: '1px solid #cbd5e1',
                fontSize: '0.85rem',
                fontFamily: 'inherit',
                resize: 'vertical'
              }}
            />
          </div>

          {/* Optional Photo URL */}
          <div>
            <label style={{ display: 'block', fontSize: '0.82rem', fontWeight: 700, color: '#334155', marginBottom: '6px' }}>
              Photo URL (Optional):
            </label>
            <input
              type="text"
              value={photoUrl}
              onChange={(e) => setPhotoUrl(e.target.value)}
              placeholder="https://..."
              style={{
                width: '100%',
                padding: '8px 12px',
                borderRadius: '8px',
                border: '1px solid #cbd5e1',
                fontSize: '0.85rem'
              }}
            />

            {photoUrl && (
              <div style={{ marginTop: '10px', borderRadius: '8px', overflow: 'hidden', height: '120px', border: '1px solid #e2e8f0' }}>
                <img src={photoUrl} alt="Evidence preview" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div
          style={{
            padding: '1rem 1.5rem',
            borderTop: '1px solid #e2e8f0',
            display: 'flex',
            justifyContent: 'flex-end',
            gap: '10px',
            backgroundColor: '#f8fafc'
          }}
        >
          <Button variant="outline" size="md" onClick={onClose} isDisabled={isSubmitting}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="md"
            leftIcon={<Send size={16} />}
            isLoading={isSubmitting}
            onClick={handleSubmit}
          >
            Submit Field Update
          </Button>
        </div>
      </div>
    </div>
  );
};
