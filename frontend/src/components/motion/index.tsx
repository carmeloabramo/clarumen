import { ReactNode, HTMLAttributes } from 'react'
import { motion, useReducedMotion, HTMLMotionProps, Variants } from 'framer-motion'
import { cn } from '@/lib/utils'

const EASE = [0.16, 1, 0.3, 1] as const

type FadeInProps = HTMLMotionProps<'div'> & {
  children: ReactNode
  delay?: number
  y?: number
  duration?: number
}

export function FadeIn({ children, delay = 0, y = 8, duration = 0.5, className, ...rest }: FadeInProps) {
  const reduce = useReducedMotion()
  if (reduce) return <div className={className}>{children}</div>
  return (
    <motion.div
      initial={{ opacity: 0, y }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration, delay, ease: EASE }}
      className={className}
      {...rest}
    >
      {children}
    </motion.div>
  )
}

type RevealProps = HTMLMotionProps<'div'> & {
  children: ReactNode
  delay?: number
  y?: number
  duration?: number
  once?: boolean
}

export function Reveal({ children, delay = 0, y = 12, duration = 0.6, once = true, className, ...rest }: RevealProps) {
  const reduce = useReducedMotion()
  if (reduce) return <div className={className}>{children}</div>
  return (
    <motion.div
      initial={{ opacity: 0, y }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once, margin: '-80px' }}
      transition={{ duration, delay, ease: EASE }}
      className={className}
      {...rest}
    >
      {children}
    </motion.div>
  )
}

type StaggerProps = HTMLAttributes<HTMLDivElement> & {
  children: ReactNode
  gap?: number
  delay?: number
  once?: boolean
}

export function Stagger({ children, gap = 0.06, delay = 0, once = true, className, ...rest }: StaggerProps) {
  const reduce = useReducedMotion()
  if (reduce) return <div className={className} {...rest}>{children}</div>
  const variants: Variants = {
    hidden: {},
    show: { transition: { staggerChildren: gap, delayChildren: delay } }
  }
  return (
    <motion.div
      initial="hidden"
      whileInView="show"
      viewport={{ once, margin: '-80px' }}
      variants={variants}
      className={className}
      {...(rest as HTMLMotionProps<'div'>)}
    >
      {children}
    </motion.div>
  )
}

type StaggerItemProps = HTMLMotionProps<'div'> & {
  children: ReactNode
  y?: number
}

export function StaggerItem({ children, y = 10, className, ...rest }: StaggerItemProps) {
  const reduce = useReducedMotion()
  if (reduce) return <div className={className}>{children}</div>
  const variants: Variants = {
    hidden: { opacity: 0, y },
    show: { opacity: 1, y: 0, transition: { duration: 0.5, ease: EASE } }
  }
  return (
    <motion.div variants={variants} className={className} {...rest}>
      {children}
    </motion.div>
  )
}

type HoverLiftProps = HTMLMotionProps<'div'> & {
  children: ReactNode
}

export function HoverLift({ children, className, ...rest }: HoverLiftProps) {
  const reduce = useReducedMotion()
  if (reduce) return <div className={className}>{children}</div>
  return (
    <motion.div
      whileHover={{ y: -2 }}
      transition={{ duration: 0.2, ease: EASE }}
      className={cn('will-change-transform', className)}
      {...rest}
    >
      {children}
    </motion.div>
  )
}

export function TextBalance({ children, className, as: As = 'span' }: { children: ReactNode; className?: string; as?: keyof JSX.IntrinsicElements }) {
  const Tag = As as any
  return <Tag className={cn('text-balance', className)}>{children}</Tag>
}

export { motion, AnimatePresence, useReducedMotion, useScroll, useSpring, useTransform } from 'framer-motion'
