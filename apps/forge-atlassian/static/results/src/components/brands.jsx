// Brand marks, one colour (the current text colour), 24 × 24, used only where a brand's name is a
// label: the screen and browser pickers, screen tags, recording titles and a pull request's code
// host. Not beside every mention.
//
// Chrome, Apple, GitHub and Bitbucket are the Simple Icons marks (CC0); Android and Safari are
// drawn here in the same style.
import React from 'react';
import { Flame, Globe } from 'lucide-react';

function Mark({ className, children, title }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="currentColor" role={title ? 'img' : undefined}
      aria-hidden={title ? undefined : 'true'} aria-label={title}>
      {children}
    </svg>
  );
}

export function ChromeLogo(props) {
  return (
    <Mark {...props}>
      <path d="M12 0C8.21 0 4.831 1.757 2.632 4.501l3.953 6.848A5.454 5.454 0 0 1 12 6.545h10.691A12 12 0 0 0 12 0zM1.931 5.47A11.943 11.943 0 0 0 0 12c0 6.012 4.42 10.991 10.189 11.864l3.953-6.847a5.45 5.45 0 0 1-6.865-2.29zm13.342 2.166a5.446 5.446 0 0 1 1.45 7.09l.002.001h-.002l-5.344 9.257c.206.01.413.016.621.016 6.627 0 12-5.373 12-12 0-1.54-.29-3.011-.818-4.364zM12 16.364a4.364 4.364 0 1 1 0-8.728 4.364 4.364 0 0 1 0 8.728Z" />
    </Mark>
  );
}

// A compass: the ring and the needle, as in Safari's mark.
export function SafariLogo(props) {
  return (
    <Mark {...props}>
      <path fillRule="evenodd" d="M12 0a12 12 0 1 1 0 24 12 12 0 0 1 0-24Zm0 2.2a9.8 9.8 0 1 0 0 19.6 9.8 9.8 0 0 0 0-19.6Z" />
      <path d="M17.66 6.34 13.4 13.4l-2.8-2.8 7.06-4.26Z" />
      <path fillOpacity=".45" d="M6.34 17.66 10.6 10.6l2.8 2.8-7.06 4.26Z" />
    </Mark>
  );
}

// Until their marks are added, Firefox and Edge use plain icons.
export function FirefoxLogo({ className }) { return <Flame className={className} aria-hidden="true" />; }
export function EdgeLogo({ className }) { return <Globe className={className} aria-hidden="true" />; }

export function AppleLogo(props) {
  return (
    <Mark {...props}>
      <path d="M16.37 12.62c-.02-2.4 1.96-3.55 2.05-3.6-1.12-1.64-2.86-1.86-3.47-1.88-1.47-.15-2.88.87-3.63.87-.76 0-1.9-.85-3.13-.83a4.63 4.63 0 0 0-3.9 2.38c-1.68 2.9-.43 7.18 1.19 9.53.8 1.15 1.74 2.44 2.97 2.39 1.2-.05 1.65-.77 3.1-.77 1.43 0 1.85.77 3.11.75 1.29-.02 2.1-1.16 2.88-2.32a10.1 10.1 0 0 0 1.31-2.69 4.18 4.18 0 0 1-2.48-3.83ZM14 5.58A4.2 4.2 0 0 0 14.97 2.5a4.3 4.3 0 0 0-2.8 1.45 4 4 0 0 0-1 2.98A3.56 3.56 0 0 0 14 5.58Z" />
    </Mark>
  );
}

export function AndroidLogo(props) {
  return (
    <Mark {...props}>
      <path d="M17.6 9.48 19.44 6.3a.38.38 0 0 0-.66-.38l-1.86 3.22a11.4 11.4 0 0 0-9.84 0L5.22 5.92a.38.38 0 1 0-.66.38L6.4 9.48A10.8 10.8 0 0 0 1 18h22a10.8 10.8 0 0 0-5.4-8.52ZM7 15.25a1.25 1.25 0 1 1 0-2.5 1.25 1.25 0 0 1 0 2.5Zm10 0a1.25 1.25 0 1 1 0-2.5 1.25 1.25 0 0 1 0 2.5Z" />
    </Mark>
  );
}

export function GitHubLogo(props) {
  return (
    <Mark {...props}>
      <path d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12" />
    </Mark>
  );
}

export function BitbucketLogo(props) {
  return (
    <Mark {...props}>
      <path d="M.778 1.213a.768.768 0 0 0-.768.892l3.263 19.81c.084.5.515.868 1.022.873H19.95a.772.772 0 0 0 .77-.646l3.27-20.03a.768.768 0 0 0-.768-.891zM14.52 15.53H9.522L8.17 8.466h7.561z" />
    </Mark>
  );
}

// The code host's mark for a pull request ("bitbucket" or "github").
export function HostLogo({ host, className }) {
  if (host === 'github') return <GitHubLogo className={className} />;
  if (host === 'bitbucket') return <BitbucketLogo className={className} />;
  return null;
}
