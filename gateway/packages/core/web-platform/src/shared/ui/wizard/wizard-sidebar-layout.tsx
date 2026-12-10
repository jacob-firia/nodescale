// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * WizardSidebarLayout - Full-page wizard with header, sidebar stepper, and footer
 *
 * Desktop layout:
 * ┌─────────────────────────────────────────────────────┐
 * │ ← Title                                             │  Header
 * ├────────────┬────────────────────────────────────────┤
 * │ 1 Select   │  Step Content (scrollable)             │
 * │ 2 Name     │                                        │
 * │ 3 Place    │                                        │
 * │            ├────────────────────────────────────────┤
 * │            │              [Back] [Next >]           │  Footer
 * └────────────┴────────────────────────────────────────┘
 *
 * Mobile: WizardMobileHeader + WizardFooter sticky at bottom.
 */

import type React from 'react'
import { useCallback, useEffect, useRef } from 'react'
import {
  ActionIcon,
  Alert,
  Button,
  Box,
  Text,
  Title,
  Tooltip,
} from '@mantine/core'
// A media query, not responsive props: switches between entirely different layout trees (mobile header/drawer/footer vs desktop sidebar); not an appearance change
import { useDisclosure, useMediaQuery, useElementSize } from '@mantine/hooks'
import {
  IconAlertCircle,
  IconChevronLeft,
  IconChevronRight,
  IconCircleCheck,
  IconX,
} from '@tabler/icons-react'
import { openConfirmModal } from '../../lib/confirm-modal'
import { WizardStepper } from './wizard-stepper'
import { WizardMobileHeader } from './wizard-mobile-header'
import { WizardMobileDrawer } from './wizard-mobile-drawer'
import { WizardFooter } from './wizard-footer'
import { WizardDeviceChip } from './wizard-device-chip'
import { WizardProgressTicks } from './wizard-progress-ticks'
import { WindowScrollProvider } from '@iot/ui/shared/contexts'
import type { WizardSidebarLayoutProps } from './wizard.types'
import classes from './wizard-sidebar-layout.module.css'

const STICKY_HEADER_STYLE = {
  position: 'sticky',
  top: 0,
  zIndex: 10,
  borderBottom: '1px solid var(--mantine-color-default-border)',
} as const

const DISABLED_BUTTON_STYLE = { cursor: 'not-allowed', opacity: 0.5 } as const

const STEP_META_STYLE = { whiteSpace: 'nowrap' } as const

export function WizardSidebarLayout({
  title,
  shortTitle,
  device,
  steps,
  currentStep,
  onStepClick,
  canProceed,
  validationMessage,
  onNext,
  onBack,
  onCancel,
  cancelLabel = 'Discard',
  isSubmitting = false,
  nextLabel = 'Next',
  submitLabel = 'Submit',
  errorMessage,
  onDismissError,
  children,
  hideSidebar = false,
  hideFooter = false,
  confirmCancel = true,
}: WizardSidebarLayoutProps): React.ReactElement {
  const isMobile = useMediaQuery('(max-width: 62em)')
  const [drawerOpened, { close: closeDrawer, toggle: toggleDrawer }] =
    useDisclosure(false)
  const { ref: mobileHeaderRef, height: mobileHeaderHeight } = useElementSize()
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    // Optional call: jsdom's Element has no scrollTo, and e2e tests step
    // through this layout.
    scrollRef.current?.scrollTo?.(0, 0)
  }, [currentStep])

  // Offset drawer below mobile wizard header
  const drawerOffset = mobileHeaderHeight

  const handleStepClick = useCallback(
    (step: number) => {
      if (onStepClick && step < currentStep) {
        onStepClick(step)
        closeDrawer()
      }
    },
    [onStepClick, currentStep, closeDrawer]
  )

  // Confirmation dialog before cancelling (skipped when confirmCancel is false)
  const handleCancelRequest = useCallback(() => {
    if (!confirmCancel) {
      onCancel()
      return
    }
    openConfirmModal({
      title: cancelLabel,
      message: 'Are you sure? All unsaved progress will be lost.',
      variant: 'danger',
      confirmLabel: cancelLabel,
      onConfirm: onCancel,
    })
  }, [confirmCancel, cancelLabel, onCancel])

  // Button size: md on mobile for 44px touch targets, sm on desktop
  const buttonSize = isMobile ? 'md' : 'sm'
  const buttonHeight = isMobile ? 44 : undefined

  const isLastStep = currentStep === steps.length

  // Unique step name for the mobile lockup and desktop meta — label, not
  // description: descriptions may repeat (two steps of one wizard can share
  // a description), and an ambiguous readout on a motion step is exactly
  // what the step name exists to prevent.
  const currentStepName = steps[currentStep - 1]?.label ?? ''

  // Desktop sidebar content (stepper only — header and nav buttons are separate)
  const sidebarContent = (
    <WizardStepper
      steps={steps}
      currentStep={currentStep}
      onStepClick={handleStepClick}
    />
  )

  // Mobile header content
  const mobileHeaderContent = (
    <WizardMobileHeader
      title={title}
      shortTitle={shortTitle}
      device={device}
      currentStepName={currentStepName}
      currentStep={currentStep}
      totalSteps={steps.length}
      onToggleDrawer={toggleDrawer}
      onTitlePress={hideSidebar ? undefined : toggleDrawer}
      drawerOpened={drawerOpened}
      onExit={handleCancelRequest}
      buttonHeight={buttonHeight}
    />
  )

  return (
    <>
      {/* Mobile Drawer */}
      {!hideSidebar && (
        <WizardMobileDrawer
          opened={drawerOpened}
          onClose={closeDrawer}
          device={device}
          steps={steps}
          currentStep={currentStep}
          onStepClick={onStepClick ? handleStepClick : undefined}
          onCancelRequest={handleCancelRequest}
          cancelLabel={cancelLabel}
          drawerOffset={drawerOffset}
        />
      )}

      {/* Fixed overlay — positioned next to AppShell sidebar on desktop, full viewport on mobile */}
      <div className={classes.overlay}>
        {isMobile ? (
          <>
            {/* Mobile Header */}
            <Box
              ref={mobileHeaderRef}
              component="header"
              bg="var(--mantine-color-default)"
              style={STICKY_HEADER_STYLE}
            >
              {mobileHeaderContent}
              {/* inside the measured Box: drawerOffset = this Box's height,
                  so ticks outside it would leave the drawer 3px short */}
              <WizardProgressTicks total={steps.length} current={currentStep} />
            </Box>

            {/* Mobile Content — same scroll host as desktop (sm gutter +
                recessed background via the module's 62em override) */}
            <Box
              ref={scrollRef}
              component="main"
              className={classes.scrollArea}
            >
              {/* The wizard owns its own scroll area; reset window-scroll so a
                  DataTable here keeps its inner scroller instead of inheriting
                  the L2 layout's mobile document-scroll model. */}
              <WindowScrollProvider value={false}>
                {children}
              </WindowScrollProvider>
            </Box>

            {/* Mobile Footer */}
            {!hideFooter && (
              <WizardFooter
                currentStep={currentStep}
                totalSteps={steps.length}
                canProceed={canProceed}
                onNext={onNext}
                onBack={onBack}
                isSubmitting={isSubmitting}
                nextLabel={nextLabel}
                submitLabel={submitLabel}
                isMobile
                buttonSize={buttonSize}
                buttonHeight={buttonHeight}
                errorMessage={errorMessage}
                onDismissError={onDismissError}
                validationMessage={validationMessage}
                hideOnMobileWhenDisabled
              />
            )}
          </>
        ) : (
          <>
            {/* Desktop Header — exit, title, device identity */}
            <header className={classes.header}>
              <ActionIcon
                variant="subtle"
                color="gray"
                size="md"
                onClick={handleCancelRequest}
                aria-label="Exit wizard"
              >
                <IconX size={20} />
              </ActionIcon>
              <Title order={2}>{title}</Title>
              {device && <WizardDeviceChip device={device} />}
              {currentStepName && (
                <Text
                  ml="auto"
                  ff="'JetBrains Mono', monospace"
                  fz="xs"
                  c="dimmed"
                  lts="0.08em"
                  style={STEP_META_STYLE}
                >
                  STEP {currentStep}/{steps.length} ·{' '}
                  {currentStepName.toUpperCase()}
                </Text>
              )}
            </header>
            <WizardProgressTicks total={steps.length} current={currentStep} />

            {/* Desktop Body — sidebar + content side by side */}
            <div className={classes.body}>
              {/* Sidebar — stepper only, full height */}
              {!hideSidebar && (
                <aside className={classes.sidebar}>{sidebarContent}</aside>
              )}

              {/* Content + Footer column */}
              <div className={classes.content}>
                {/* Scrollable Content */}
                <div ref={scrollRef} className={classes.scrollArea}>
                  {errorMessage && (
                    <Alert
                      color="red"
                      icon={<IconAlertCircle size={20} />}
                      py="xs"
                      mb="md"
                      withCloseButton={!!onDismissError}
                      onClose={onDismissError}
                    >
                      {errorMessage}
                    </Alert>
                  )}
                  <WindowScrollProvider value={false}>
                    {children}
                  </WindowScrollProvider>
                </div>

                {/* Desktop Footer — nav buttons, right of sidebar */}
                {!hideFooter && (
                  <footer className={classes.footer}>
                    {/* Persistent why-is-Next-locked hint — the tooltip
                        version only surfaces on hover, which nobody
                        discovers mid-task. */}
                    {!canProceed && validationMessage && (
                      <Text
                        size="sm"
                        c="dimmed"
                        style={{ marginRight: 'auto' }}
                      >
                        {validationMessage}
                      </Text>
                    )}
                    {currentStep > 1 && (
                      <Button
                        variant="subtle"
                        size={buttonSize}
                        onClick={onBack}
                        leftSection={<IconChevronLeft size={16} />}
                      >
                        Back
                      </Button>
                    )}
                    <Tooltip
                      label={validationMessage}
                      disabled={canProceed || !validationMessage}
                      position="top"
                      withArrow
                    >
                      <div>
                        {!isLastStep ? (
                          <Button
                            variant={canProceed ? 'filled' : 'outline'}
                            size={buttonSize}
                            onClick={canProceed ? onNext : undefined}
                            rightSection={<IconChevronRight size={16} />}
                            style={
                              !canProceed ? DISABLED_BUTTON_STYLE : undefined
                            }
                          >
                            {nextLabel}
                          </Button>
                        ) : (
                          <Button
                            variant={
                              canProceed && !isSubmitting ? 'filled' : 'outline'
                            }
                            color="green"
                            size={buttonSize}
                            onClick={
                              canProceed && !isSubmitting ? onNext : undefined
                            }
                            leftSection={<IconCircleCheck size={18} />}
                            loading={isSubmitting}
                            style={
                              !canProceed && !isSubmitting
                                ? DISABLED_BUTTON_STYLE
                                : undefined
                            }
                          >
                            {isSubmitting ? 'Processing...' : submitLabel}
                          </Button>
                        )}
                      </div>
                    </Tooltip>
                  </footer>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </>
  )
}
