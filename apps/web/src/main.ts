import { mountApp } from './app';
import './style.css';

const ROOT_ELEMENT_ID = 'app';

const root = document.getElementById(ROOT_ELEMENT_ID);
if (root === null) {
  throw new Error(`Missing #${ROOT_ELEMENT_ID} root element`);
}
mountApp(root);
