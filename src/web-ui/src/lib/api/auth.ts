import type { components } from "../api-types";
import { ApiRequestError, AuthExpiredError, type APIClient } from "./base";

export type TokenResponse = components["schemas"]["Token"];
export type User = components["schemas"]["UserResponse"];
export type UserUpdate = components["schemas"]["UserUpdate"];
export type PresignedUploadResponse =
  components["schemas"]["PresignedUploadResponse"];
export type VerifyEmailResponse = components["schemas"]["VerifyEmailResponse"];
export type ResendVerificationResponse = components["schemas"]["ResendVerificationResponse"];
export type ForgotPasswordResponse = components["schemas"]["ForgotPasswordResponse"];
export type ForgotPasswordVerifyResponse = components["schemas"]["ForgotPasswordVerifyResponse"];
export type ForgotPasswordVerifyError = components["schemas"]["ForgotPasswordVerifyError"];
export type ResetPasswordResponse = components["schemas"]["ResetPasswordResponse"];
export type KenniStartResponse = components["schemas"]["KenniStartResponse"];

// Set from the moment a logout clears this browser until the backend has
// expired the refresh cookie. Script cannot delete an HttpOnly cookie, so a
// logout whose request failed leaves the cookie behind; without this marker
// restoreSession() would sign the person straight back in on the next load.
const LOGOUT_PENDING_KEY = "logout_pending";

export class VerifyCodeError extends Error {
  constructor(
    message: string,
    public attemptsRemaining: number,
  ) {
    super(message);
  }
}

export class AuthClient {
  constructor(private client: APIClient) {}

  async register(data: {
    email: string;
    password: string;
    kennitala: string;
  }): Promise<User> {
    return this.client.request<User>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({
        ...data,
        first_name: "",
        last_name: "",
      }),
    });
  }

  async login(email: string, password: string): Promise<TokenResponse> {
    const response = await this.client.request<TokenResponse>("/api/auth/login", {
      method: "POST",
      // Without this the browser discards the refresh cookie the response sets.
      credentials: "include",
      body: JSON.stringify({ email, password }),
    });
    this.client.setSession(response.access_token);
    localStorage.removeItem(LOGOUT_PENDING_KEY);
    return response;
  }

  // Expires the refresh cookie in this browser. It does not revoke the token:
  // the backend keeps no record of sessions to revoke.
  async logout(): Promise<void> {
    localStorage.setItem(LOGOUT_PENDING_KEY, "1");
    await this.client.request("/api/auth/logout", {
      method: "POST",
      credentials: "include",
    });
    localStorage.removeItem(LOGOUT_PENDING_KEY);
  }

  // For a browser holding no access token. The refresh cookie may still be
  // there (it outlives localStorage), in which case this ends with an access
  // token in hand. Throws AuthExpiredError when there is no session, and
  // AuthTransientError when the backend could not be asked.
  async restoreSession(): Promise<void> {
    if (localStorage.getItem(LOGOUT_PENDING_KEY)) {
      await this.logout().catch(() => {});
      throw new AuthExpiredError();
    }
    await this.client.refreshSession();
  }

  async getCurrentUser(): Promise<User> {
    return this.client.request<User>("/api/auth/me");
  }

  async updateCurrentUser(data: UserUpdate): Promise<User> {
    return this.client.request<User>("/api/auth/me", {
      method: "PUT",
      body: JSON.stringify(data),
    });
  }

  // Avatar: the same reserve → PUT → complete flow as project images, scoped
  // to the signed-in user. See lib/avatarUpload.ts for the driver.
  async getAvatarUploadUrl(
    filename: string,
    contentType: string,
    fileSize: number,
  ): Promise<PresignedUploadResponse> {
    return this.client.request<PresignedUploadResponse>("/api/auth/me/avatar/upload-url", {
      method: "POST",
      body: JSON.stringify({
        filename,
        content_type: contentType,
        file_size: fileSize,
      }),
    });
  }

  async completeAvatarUpload(
    imageId: string,
    dimensions: { width: number; height: number } | null,
  ): Promise<User> {
    return this.client.request<User>(`/api/auth/me/avatar/${imageId}/complete`, {
      method: "POST",
      body: JSON.stringify(dimensions ?? {}),
    });
  }

  async removeAvatar(): Promise<User> {
    return this.client.request<User>("/api/auth/me/avatar", { method: "DELETE" });
  }

  async verifyEmail(code: string): Promise<VerifyEmailResponse> {
    return this.client.request<VerifyEmailResponse>("/api/auth/verify-email", {
      method: "POST",
      body: JSON.stringify({ code }),
    });
  }

  async resendVerification(): Promise<ResendVerificationResponse> {
    return this.client.request<ResendVerificationResponse>("/api/auth/resend-verification", {
      method: "POST",
    });
  }

  // Identity verification with Kenni: `start` returns the URL to send the
  // browser to; Kenni sends it back to /verify-identity/callback, which hands
  // the code and state to `completeKenniVerification`. The state is single-use.
  async startKenniVerification(): Promise<KenniStartResponse> {
    return this.client.request<KenniStartResponse>("/api/auth/kenni/start", {
      method: "POST",
    });
  }

  async completeKenniVerification(code: string, state: string): Promise<User> {
    return this.client.request<User>("/api/auth/kenni/callback", {
      method: "POST",
      body: JSON.stringify({ code, state }),
    });
  }

  async forgotPassword(email: string): Promise<ForgotPasswordResponse> {
    return this.client.request<ForgotPasswordResponse>("/api/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ email }),
    });
  }

  async forgotPasswordVerify(email: string, code: string): Promise<ForgotPasswordVerifyResponse> {
    try {
      return await this.client.request<ForgotPasswordVerifyResponse>("/api/auth/forgot-password/verify", {
        method: "POST",
        body: JSON.stringify({ email, code }),
      });
    } catch (err) {
      if (err instanceof ApiRequestError) {
        const body = err.body as ForgotPasswordVerifyError;
        throw new VerifyCodeError(err.message, body.attempts_remaining);
      }
      throw err;
    }
  }

  async resetPassword(resetToken: string, newPassword: string): Promise<ResetPasswordResponse> {
    return this.client.request<ResetPasswordResponse>("/api/auth/reset-password", {
      method: "POST",
      body: JSON.stringify({ reset_token: resetToken, new_password: newPassword }),
    });
  }
}
