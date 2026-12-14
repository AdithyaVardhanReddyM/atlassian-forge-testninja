// Tasks and session live in localStorage so the demo needs no backend.
const KEY = 'ninja-tasks:v1';
const SESSION = 'ninja-tasks:session';
export const TEST_ACCOUNT = { email: 'reviewer@ninjatasks.test', password: 'shuriken-42', name: 'Riley Reviewer' };

const SEED = [
  { id: 1, title: 'Sharpen the release checklist', priority: 'high', done: false, archived: false },
  { id: 2, title: 'Review onboarding copy', priority: 'medium', done: true, archived: false },
  { id: 3, title: 'Plan sprint demo', priority: 'low', done: false, archived: false },
  { id: 4, title: 'Fix flaky Login test', priority: 'high', done: true, archived: false },
];

export function loadTasks() {
  if (new URLSearchParams(window.location.search).get('reset')) localStorage.removeItem(KEY);
  try { return JSON.parse(localStorage.getItem(KEY)) || SEED; } catch { return SEED; }
}
export const saveTasks = (tasks) => localStorage.setItem(KEY, JSON.stringify(tasks));
export const currentUser = () => { try { return JSON.parse(localStorage.getItem(SESSION)); } catch { return null; } };
export function signIn(email, password) {
  if (email.trim().toLowerCase() === TEST_ACCOUNT.email && password === TEST_ACCOUNT.password) {
    const user = { email: TEST_ACCOUNT.email, name: TEST_ACCOUNT.name };
    localStorage.setItem(SESSION, JSON.stringify(user));
    return user;
  }
  return null;
}
export const signOut = () => localStorage.removeItem(SESSION);
