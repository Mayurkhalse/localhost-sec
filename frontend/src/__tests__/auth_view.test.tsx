import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { AuthView } from '../components/AuthView';
import * as api from '../services/api';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api');
  return {
    ...actual,
    loginUser: vi.fn(),
    registerUser: vi.fn(),
  };
});

describe('AuthView Sign In & Register', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('toggles between Sign in and Register, shows bootstrap secret for privileged roles, and submits registration', async () => {
    const onAuthSuccess = vi.fn();
    vi.mocked(api.registerUser).mockResolvedValueOnce({
      access_token: 'tok-123',
      user_id: 'u-1',
      username: 'new_viewer',
      roles: ['VIEWER'],
      permissions: ['read'],
    });

    render(<AuthView user={null} onLogout={vi.fn()} onAuthSuccess={onAuthSuccess} />);

    // Default mode is Sign in
    expect(screen.getByLabelText('Username')).toBeInTheDocument();
    expect(screen.getByLabelText('Password')).toBeInTheDocument();

    // Switch to Register
    fireEvent.click(screen.getByRole('tab', { name: 'Register' }));
    expect(screen.getByLabelText('Email')).toBeInTheDocument();
    expect(screen.queryByPlaceholderText('BASTIONX_BOOTSTRAP_SECRET')).not.toBeInTheDocument();

    // Selecting ADMIN reveals bootstrap secret input
    fireEvent.change(screen.getByLabelText('Role'), { target: { value: 'ADMIN' } });
    expect(screen.getByPlaceholderText('BASTIONX_BOOTSTRAP_SECRET')).toBeInTheDocument();

    // Switch back to VIEWER and submit
    fireEvent.change(screen.getByLabelText('Role'), { target: { value: 'VIEWER' } });
    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'new_viewer' } });
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'new_viewer@bastionx.local' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'ViewerPass!2026' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }));

    await waitFor(() => {
      expect(api.registerUser).toHaveBeenCalledWith(
        'new_viewer',
        'new_viewer@bastionx.local',
        'ViewerPass!2026',
        'VIEWER',
        undefined
      );
      expect(onAuthSuccess).toHaveBeenCalled();
    });
  });

  it('displays active session details and calls onLogout when signed in', () => {
    const onLogout = vi.fn();
    render(
      <AuthView
        user={{
          user_id: 'u-2',
          username: 'ops_user',
          roles: ['SECURITY_OPERATOR'],
          permissions: ['range:create', 'defense:execute'],
          tenant_id: 'default',
        }}
        onLogout={onLogout}
      />
    );

    expect(screen.getByTestId('auth-view-signed-in')).toBeInTheDocument();
    expect(screen.getByText('ops_user')).toBeInTheDocument();
    expect(screen.getByText('SECURITY_OPERATOR')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Sign out/i }));
    expect(onLogout).toHaveBeenCalledTimes(1);
  });
});
