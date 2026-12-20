import '@ant-design/v5-patch-for-react-19';
import { currentMode } from './theme';

document.documentElement.lang = 'zh-CN';
document.documentElement.dataset.theme = currentMode();
