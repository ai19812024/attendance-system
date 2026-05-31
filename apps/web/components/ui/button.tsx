"use client";

import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/cn";

const buttonVariants = cva(
  // Base — every button shares these.
  [
    "inline-flex items-center justify-center gap-2 select-none",
    "font-medium text-[13px] leading-none",
    "rounded-md border border-transparent",
    "transition-[transform,background-color,border-color,box-shadow,color] duration-base ease-out",
    "disabled:opacity-50 disabled:cursor-not-allowed disabled:pointer-events-none",
    "active:scale-[0.985] focus-visible:outline-none",
  ].join(" "),
  {
    variants: {
      variant: {
        // Primary — brand gradient + glow. Reads as the "do this" CTA.
        primary: [
          "text-text-on-brand bg-brand-500",
          "bg-gradient-to-b from-brand-500 to-brand-600",
          "shadow-glow",
          "hover:from-brand-600 hover:to-brand-700",
          "hover:shadow-brand",
        ].join(" "),
        // Secondary — soft surface chip, clear border, subtle lift.
        secondary: [
          "bg-surface border-border text-text-1 shadow-e1",
          "hover:bg-surface-2 hover:border-border-strong",
        ].join(" "),
        // Tertiary — brand-tinted background; reads as a recommended action.
        tertiary: [
          "bg-brand-50 border-brand-100 text-brand-700",
          "hover:bg-brand-100",
        ].join(" "),
        // Ghost — almost invisible until hover. Use for tertiary actions.
        ghost: "text-text-2 hover:bg-surface-2 hover:text-text-1",
        // Danger — destructive ops only.
        danger: [
          "bg-danger-500 text-white",
          "bg-gradient-to-b from-danger-500 to-danger-700",
          "hover:from-danger-700 hover:to-danger-700",
        ].join(" "),
      },
      size: {
        sm:   "px-3 py-1.5 text-[12px] rounded-md",
        md:   "px-4 py-2",
        lg:   "px-5 py-2.5 text-[14px] rounded-lg",
        icon: "h-9 w-9 p-0 justify-center",
      },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, ...props }, ref) => (
    <button
      ref={ref}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  ),
);
Button.displayName = "Button";
