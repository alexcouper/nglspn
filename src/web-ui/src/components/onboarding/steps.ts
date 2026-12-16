import type { ComponentType } from "react";
import { VerifyEmailStep } from "./VerifyEmailStep";
import { VerifyIdentityStep } from "./VerifyIdentityStep";
import { CompleteProfileStep } from "./CompleteProfileStep";

export interface OnboardingStepProps {
  onComplete: () => void;
}

export const ONBOARDING_STEP_COMPONENTS: Record<string, ComponentType<OnboardingStepProps>> = {
  "verify-email": VerifyEmailStep,
  "verify-identity": VerifyIdentityStep,
  "complete-profile": CompleteProfileStep,
};
