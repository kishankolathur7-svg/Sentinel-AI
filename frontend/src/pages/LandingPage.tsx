import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router'
import chaaruseelan from '../assets/team/chaaruseelan.jpg'
import juneshSravan from '../assets/team/junesh-sravan.jpg'
import rangaVenkataSai from '../assets/team/ranga-venkata-sai.jpg'
import saiVarshith from '../assets/team/sai-varshith.jpg'
import venkyKishan from '../assets/team/venky-kishan.jpg'
import { BackToTop } from '../components/BackToTop'
import { Logo } from '../components/Logo'
import { GitHubIcon, LinkedInIcon } from '../components/ProviderIcons'
import { usePlayOnScroll } from '../hooks/usePlayOnScroll'
import './LandingPage.css'

const SECTIONS = [
  { href: '#signs', label: 'The signs' },
  { href: '#record', label: 'The record' },
  { href: '#roles', label: 'Roles' },
  { href: '#team', label: 'Team' },
]

const TRIPS = [
  {
    question: 'Which month had the highest sales?',
    from: 'A CSV file',
    to: 'Totals and a short report',
    stops: 3,
  },
  {
    question: 'What does this contract say about refunds?',
    from: 'A contract',
    to: 'An answer that shows where it came from',
    stops: 2,
  },
  {
    question: 'What changed in this policy?',
    from: 'Approved websites',
    to: 'A summary of the changes',
    stops: 4,
  },
]

const RECORD = [
  { time: '10:02', what: 'Alice created a task', result: 'Started' },
  { time: '10:02', what: 'The AI read sales.csv', result: 'Allowed' },
  { time: '10:03', what: 'The AI tried to open a payroll file', result: 'Blocked' },
  { time: '10:03', what: 'The AI asked to send an email', result: 'Waiting' },
  { time: '10:05', what: 'Alice approved the email', result: 'Approved' },
]

const ROLES = [
  {
    name: 'User',
    firstStop: 'Your dashboard',
    text: 'Give the AI work, upload files and read the results.',
  },
  {
    name: 'Auditor',
    firstStop: 'The auditor dashboard',
    text: 'Check what happened, when, and who was involved.',
  },
  { name: 'Admin', firstStop: 'The admin dashboard', text: 'Keep an eye on the whole system.' },
]

interface Member {
  name: string
  photo: string
  linkedIn: string
  gitHub: string
  job: string
  text: string
}

const TEAM: Member[] = [
  {
    name: 'K RANGA VENKATA SAI',
    photo: rangaVenkataSai,
    linkedIn: 'https://www.linkedin.com/in/kumpati-ranga-venkata-sai-39a304380/',
    gitHub: 'https://github.com/RangaVenkataSai',
    job: 'Generative AI Engineer',
    text: 'Connects the AI models and document answers.',
  },
  {
    name: 'K VENKY KISHAN',
    photo: venkyKishan,
    linkedIn: 'https://www.linkedin.com/in/venkey-kolathur-19b40137b/',
    gitHub: 'https://github.com/kishankolathur7-svg',
    job: 'AI Engineer',
    text: 'Writes the safety rules and approvals.',
  },
  {
    name: 'K S CHAARUSEELAN',
    photo: chaaruseelan,
    linkedIn: 'https://www.linkedin.com/in/chaaru-seelan-65538a311/',
    gitHub: 'https://github.com/chaaru-hub',
    job: 'Full Stack Developer',
    text: 'Builds the website, login and API.',
  },
  {
    name: 'A JUNESH SRAVAN',
    photo: juneshSravan,
    linkedIn: 'https://www.linkedin.com/in/arige-junesh-sravan-1444423a5/',
    gitHub: 'https://github.com/juneshsravan',
    job: 'Machine Learning and Data Engineer',
    text: 'Looks after the data and the audit record.',
  },
  {
    name: 'P SAI VARSHITH',
    photo: saiVarshith,
    linkedIn: 'https://www.linkedin.com/in/sai-varshith-prathipati-2007oct2/',
    gitHub: 'https://github.com/saivarshithprathipati1-ship-it',
    job: 'Generative AI and AI Agents Engineer',
    text: 'Builds the agents that carry out each task.',
  },
]

const EDGE = 'px-[clamp(1.25rem,5vw,4.5rem)]'
const BIG = 'text-[clamp(3.75rem,8.6vw,7.75rem)] leading-[0.86] tracking-[-0.015em]'

/** What visitors see at "/". Everything on it is an example, not live data. */
export function LandingPage() {
  const page = useRef<HTMLDivElement>(null)
  usePlayOnScroll(page)
  useEffect(() => {
    document.title = 'Sentinel AI'
  }, [])

  return (
    <div id="top" ref={page} className="landing">
      <header className={`first-screen overflow-hidden pt-4 pb-12 ${EDGE}`}>
        <nav
          aria-label="Main"
          className="flex flex-wrap items-center justify-between gap-x-8 gap-y-1 max-lg:pb-9"
        >
          <a href="#top" className="py-2.5 no-underline">
            <Logo />
          </a>
          <div className="flex flex-wrap items-center gap-x-6">
            {SECTIONS.map(({ href, label }) => (
              <a key={href} href={href} className="py-2.5 font-medium no-underline hover:underline">
                {label}
              </a>
            ))}
            <Link to="/login" className="button">
              Log in
            </Link>
          </div>
        </nav>

        <h1 className="first-screen-title leading-[0.8]">
          The AI runs.
          <br />
          It stops for you.
        </h1>
        <div className="first-screen-intro flex flex-wrap items-center justify-between gap-x-16 gap-y-6">
          <p className="max-w-[52ch] text-xl">
            Sentinel AI checks every step an AI agent wants to take, stops before the risky ones, and
            keeps a record nobody can edit.
          </p>
          <Link to="/login" className="button border-signal bg-signal">
            Give it a task
          </Link>
        </div>
        <ExampleTask />
      </header>

      <main>
        <Section id="signs" title="Three signs to know" className="bg-ink text-white">
          <ul className="grid grid-cols-[repeat(auto-fit,minmax(15.5rem,1fr))] gap-x-14 gap-y-12">
            <Sign
              name="sign-runs"
              title="It runs"
              text="A safe step goes ahead by itself. You don’t have to watch."
            >
              <path pathLength="1" className="sign-line" d="M0 60H240" stroke="white" strokeWidth="16" />
              <circle cx="120" cy="60" r="26" className="fill-ink" stroke="white" strokeWidth="13" />
            </Sign>
            <Sign
              name="sign-blocked"
              title="It’s blocked"
              text="A forbidden step never runs, even if the AI asks for it."
            >
              <path pathLength="1" className="sign-line" d="M0 60H78" stroke="white" strokeWidth="16" />
              <path className="sign-wall" d="M84 24V96" stroke="white" strokeWidth="16" />
              <path d="M112 60H240" stroke="#5e5e60" strokeWidth="16" strokeDasharray="16 16" />
            </Sign>
            <Sign
              name="sign-waits"
              title="It waits for you"
              text="A risky step stops until a person says yes or no."
            >
              <path pathLength="1" className="sign-line" d="M0 60H120" stroke="white" strokeWidth="16" />
              <path d="M120 60H240" stroke="#5e5e60" strokeWidth="16" strokeDasharray="16 16" />
              <circle cx="120" cy="60" r="56" className="fill-signal" />
            </Sign>
          </ul>
        </Section>

        <Section title="Where can it take you?" className="bg-white">
          <ul className="space-y-[clamp(2.75rem,5vw,4.25rem)]">
            {TRIPS.map(({ question, from, to, stops }) => (
              <li key={question}>
                <h3 className="mb-4 text-[clamp(2.25rem,4.2vw,3.5rem)] leading-[0.95]">{question}</h3>
                <div className="grid items-center gap-x-5 gap-y-3 text-lg font-semibold md:grid-cols-[10.5rem_1fr_13rem]">
                  <span>{from}</span>
                  <span
                    aria-hidden="true"
                    data-play
                    className="relative flex h-6.5 items-center justify-evenly"
                  >
                    <span className="trip-line absolute inset-x-0 h-2.5 bg-ink" />
                    {Array.from({ length: stops }, (_, index) => (
                      <span
                        key={index}
                        style={{ '--part': (index + 1) / (stops + 1) } as CSSProperties}
                        className="trip-stop relative size-6.5 rounded-full border-7 border-ink bg-white"
                      />
                    ))}
                  </span>
                  <span>{to}</span>
                </div>
              </li>
            ))}
          </ul>
        </Section>

        <Section
          id="record"
          title="Nobody can edit the record"
          intro="Every request, step and decision goes up on the board, in order. When someone asks why, you can show them."
          className="bg-signal text-white"
        >
          <ol
            data-play
            className="board divide-y divide-white/25 bg-ink px-[clamp(1.1rem,3vw,2.75rem)] py-[clamp(0.5rem,1.4vw,1.25rem)] font-sign text-[clamp(1.55rem,3.4vw,2.75rem)] leading-none font-bold"
          >
            {RECORD.map(({ time, what, result }) => (
              <li
                key={what}
                className="flex items-baseline gap-[clamp(0.9rem,3vw,3rem)] py-[clamp(0.9rem,1.5vw,1.25rem)]"
              >
                <span className="text-soft tabular-nums">{time}</span>
                <span className="min-w-0 flex-1">{what}</span>
                <span className={result === 'Waiting' ? 'text-[#ff5340]' : ''}>{result}</span>
              </li>
            ))}
          </ol>
        </Section>

        <Section id="roles" title="One login, your own first stop">
          <RoleLines />
          <dl className="grid gap-y-9 lg:grid-cols-3">
            {ROLES.map(({ name, firstStop, text }) => (
              <div key={name} className="pr-10">
                <dt className="font-sign text-6xl leading-[0.95] font-extrabold">
                  <span
                    aria-hidden="true"
                    className="mb-4.5 block size-11 rounded-full border-10 border-ink bg-white"
                  />
                  {name}
                </dt>
                <dd className="mt-1.5 text-lg">
                  <strong>First stop: {firstStop}</strong>
                  <br />
                  {text}
                </dd>
              </div>
            ))}
          </dl>
        </Section>

        <Section id="team" title="Meet the team" className="bg-white">
          <ul data-play className="crew">
            {TEAM.map(({ name, photo, linkedIn, gitHub, job, text }) => (
              <li key={name}>
                <span aria-hidden="true" className="crew-line" />
                <div className="crew-person">
                  <span className="crew-circle">
                    <img src={photo} alt="" loading="lazy" />
                  </span>
                  <Bubble href={linkedIn} label={`${name} on LinkedIn`} look="crew-linkedin">
                    <LinkedInIcon />
                  </Bubble>
                  <Bubble href={gitHub} label={`${name} on GitHub`} look="crew-github">
                    <GitHubIcon />
                  </Bubble>
                </div>
                <div className="pt-3 lg:pt-5">
                  <h3 className="crew-name text-[2rem] leading-none text-balance">{name}</h3>
                  <p className="font-bold">{job}</p>
                  <p className="pt-1 text-base text-balance text-muted">{text}</p>
                </div>
              </li>
            ))}
          </ul>
        </Section>

        <section className={`relative overflow-hidden bg-ink py-[clamp(3.75rem,8vw,7rem)] text-white ${EDGE}`}>
          <span
            aria-hidden="true"
            data-play
            className="last-circle absolute top-1/2 -right-[2%] hidden aspect-square w-[39%] -translate-y-1/2 rounded-full bg-signal lg:block"
          />
          <div className="relative">
            <h2 className="text-[clamp(4.75rem,13vw,11.9rem)] leading-[0.82] tracking-[-0.015em]">
              Give the AI
              <br />
              its first task
            </h2>
            <Link to="/login" className="button mt-10 border-white bg-white text-ink">
              Log in
            </Link>
          </div>
        </section>
      </main>

      <BackToTop />
      <footer className={`py-7 ${EDGE}`}>
        <Logo />
      </footer>
    </div>
  )
}

interface SectionProps {
  id?: string
  title: string
  intro?: string
  className?: string
  children: ReactNode
}

function Section({ id, title, intro, className = '', children }: SectionProps) {
  return (
    <section id={id} className={`py-[clamp(3.75rem,8vw,7rem)] ${EDGE} ${className}`}>
      <div className="mb-[clamp(2rem,4.4vw,4rem)] flex flex-wrap items-end justify-between gap-x-16 gap-y-6">
        <h2 className={`min-w-0 ${intro ? 'flex-[1.6_1_20rem]' : ''} ${BIG}`}>{title}</h2>
        {intro && <p className="max-w-[38ch] flex-[1_1_18rem] text-xl">{intro}</p>}
      </div>
      {children}
    </section>
  )
}

/**
 * One line that splits towards the three roles below it.
 * The columns grow with the screen but the circles do not. So each branch starts at its column's
 * edge (in %), and everything inside it is in pixels: 22 is the middle of a circle.
 */
function RoleLines() {
  const branch = 'M-60 40H-50L22 112V190'
  return (
    <svg
      aria-hidden="true"
      data-play
      className="role-lines -mb-1.5 hidden h-47.5 w-full overflow-visible fill-none stroke-ink stroke-14 lg:block"
    >
      {/* pathLength makes every line count as 1 long, which the drawing animation needs. */}
      <path pathLength="1" d="M22 40V190" className="role-line-1" />
      <svg x="-50" className="overflow-visible">
        <line pathLength="1" x1="72" y1="40" x2="66.667%" y2="40" className="role-line-main" />
      </svg>
      <svg x="33.333%" className="overflow-visible">
        <path pathLength="1" d={branch} className="role-line-2" />
      </svg>
      <svg x="66.667%" className="overflow-visible">
        <path pathLength="1" d={branch} className="role-line-3" />
      </svg>
      <circle cx="22" cy="40" r="20" className="fill-signal stroke-signal" />
    </svg>
  )
}

interface SignProps {
  name: string
  title: string
  text: string
  children: ReactNode
}

function Sign({ name, title, text, children }: SignProps) {
  return (
    <li>
      <svg aria-hidden="true" data-play viewBox="0 0 240 120" className={`sign ${name} block w-full max-w-75`}>
        {children}
      </svg>
      <h3 className="mt-6 mb-1.5 text-[2.875rem] leading-[0.95]">{title}</h3>
      <p className="max-w-[32ch] text-lg text-soft">{text}</p>
    </li>
  )
}

type Choice = 'approved' | 'rejected' | null

/** A small demo: nothing is sent anywhere. */
function ExampleTask() {
  const [choice, setChoice] = useState<Choice>(null)
  const end = choice === null ? 'Not sent yet' : choice === 'approved' ? 'Email sent' : 'Nothing sent'

  return (
    <section aria-labelledby="example">
      <p id="example" className="mb-2 text-lg font-semibold">
        Example task: add up the sales and email the total to our client.
      </p>
      <ol className="route">
        <RouteStop title="You ask" text="Type the task and add sales.csv" />
        <RouteStop title="Read the file" text="Allowed by the rules" />
        <RouteStop title="Add up the sales" text="Allowed by the rules" />
        <li className="route-stop route-turn">
          <span aria-hidden="true" className="route-line" />
          <div className="route-question" aria-live="polite">
            <p className="route-question-title font-sign leading-[0.9] font-extrabold">
              {choice === null
                ? 'Email the client?'
                : choice === 'approved'
                  ? 'You approved it.'
                  : 'You rejected it.'}
            </p>
            {choice === null ? (
              <>
                <p className="mt-2 mb-3">This leaves your company.</p>
                <div className="flex justify-center gap-2">
                  <button type="button" className="button px-5" onClick={() => setChoice('approved')}>
                    Approve
                  </button>
                  <button
                    type="button"
                    className="button-quiet border-white px-5 text-white"
                    onClick={() => setChoice('rejected')}
                  >
                    Reject
                  </button>
                </div>
              </>
            ) : (
              <button
                type="button"
                className="mt-2 min-h-11 cursor-pointer font-bold underline underline-offset-4"
                onClick={() => setChoice(null)}
              >
                Try the other choice
              </button>
            )}
          </div>
        </li>
        <RouteStop
          title={end}
          text={choice === null ? 'The AI waits for your answer' : 'Your decision is in the record'}
          ahead={choice !== 'approved'}
        />
      </ol>
    </section>
  )
}

function RouteStop({ title, text, ahead }: { title: string; text: string; ahead?: boolean }) {
  return (
    <li className={`route-stop ${ahead ? 'route-ahead' : ''}`}>
      <span aria-hidden="true" className="route-line" />
      <span aria-hidden="true" className="route-circle" />
      <p className="route-above font-sign text-[2.125rem] leading-[0.95] font-extrabold">{title}</p>
      <p className="route-below text-muted">{text}</p>
    </li>
  )
}

interface BubbleProps {
  href: string
  label: string
  look: string
  children: ReactNode
}

/** Pops up from a team photo when someone points at the photo. */
function Bubble({ href, label, look, children }: BubbleProps) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`${label} (opens a new tab)`}
      className={`crew-bubble ${look}`}
    >
      {children}
    </a>
  )
}
