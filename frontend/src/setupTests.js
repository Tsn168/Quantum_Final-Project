// jest-dom adds custom jest matchers for asserting on DOM nodes.
// allows you to do things like:
// expect(element).toHaveTextContent(/react/i)
// learn more: https://github.com/testing-library/jest-dom
import '@testing-library/jest-dom';

// Tests run against the fake backend (src/api/mock.js), not a live server.
process.env.REACT_APP_USE_MOCK = 'true';
