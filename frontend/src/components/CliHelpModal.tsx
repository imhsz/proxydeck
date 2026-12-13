import { Check, Clipboard, TerminalSquare } from 'lucide-react';
import { useState } from 'react';
import { Button, Modal } from './ui';

function CommandBlock({ title, description, command }: { title: string; description: string; command: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(command);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  };
  return <div className="command-block"><div><span><strong>{title}</strong><small>{description}</small></span><button type="button" onClick={copy} aria-label={`复制${title}命令`}>{copied ? <Check size={15} /> : <Clipboard size={15} />}{copied ? '已复制' : '复制'}</button></div><pre><code>{command}</code></pre></div>;
}

export function CliHelpModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  return <Modal open={open} onClose={onClose} title="CLI 快捷管理" description="适合快速创建、批量脚本和自动化；命令输出默认中文，追加全局 --json 可机器读取。" wide footer={<><span className="modal-foot-note"><TerminalSquare size={14} />密码通过隐藏提示、环境变量或标准输入读取</span><Button variant="secondary" onClick={onClose}>关闭</Button></>}>
    <div className="cli-guide">
      <CommandBlock title="① 安装命令" description="在项目根目录执行一次，之后可直接使用 proxydeck" command="python -m pip install -e ./backend" />
      <CommandBlock title="② 发现真实代理进程" description="只看常见代理且尚未托管的进程；首次会隐藏提示输入密码" command="proxydeck discover --proxy --unmanaged" />
      <CommandBlock title="③ 按 PID 接管现有进程" description="将 12345 换成 discover 实际返回的 PID；默认使用第一个监听端口" command="proxydeck adopt 12345 --name xray-main --auto-restart" />
      <CommandBlock title="④ 一条命令创建并启动" description="每个 --arg 是一个完整参数；以短横线开头的值使用 --arg= 形式" command={'proxydeck quick --name mihomo-main --command "C:\\Tools\\mihomo.exe" --arg=-f --arg="C:\\Tools\\mihomo\\config.yaml" --port 7890 --health tcp --start'} />
      <div className="cli-more"><span>常用后续操作</span><code>proxydeck ps</code><code>proxydeck restart 1</code><code>proxydeck logs 1 --tail 200</code><code>proxydeck subscriptions --refresh 1</code><code>proxydeck --json overview</code></div>
      <div className="cli-note">远程后端使用 <code>--url https://你的域名</code>。自动化密钥优先通过环境变量注入；标准输入方式追加全局 <code>--password-stdin</code>，不要把密码直接写成命令参数。</div>
    </div>
  </Modal>;
}
