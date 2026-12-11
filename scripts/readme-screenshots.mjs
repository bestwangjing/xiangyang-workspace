import {chromium} from 'playwright';
import fs from 'node:fs/promises';

const base=process.env.XIANGYANG_SCREENSHOT_URL;
if(!base)throw new Error('请将 XIANGYANG_SCREENSHOT_URL 指向独立的空数据库实例。');
const browser=await chromium.launch({channel:'msedge',headless:true});
try{
  const context=await browser.newContext({viewport:{width:1440,height:940}});
  await context.request.get(base+'/api/session');
  const load=async path=>{
    const response=await context.request.get(base+'/api'+path);
    if(!response.ok())throw new Error('截图实例读取失败：'+path);
    return response.json();
  };
  const [profile,dashboard,posts,articles,insights]=await Promise.all([
    load('/profile'),load('/dashboard'),load('/publications'),load('/wechat/articles'),load('/wechat/manage/insights')
  ]);
  if(profile.profile_version!==1||profile.wechat_account||Object.values(profile.homepages).some(Boolean)||
     dashboard.accounts.some(account=>account.metrics?.observed_at)||posts.length||articles.items.length||insights.length)
    throw new Error('截图实例含有用户数据，请改用全新数据目录。');
  const out='docs/screenshots';
  await fs.mkdir(out,{recursive:true});
  const page=await context.newPage();
  for(const [route,file,heading] of [['home','home.png','工作概览'],['wechat-management','wechat-management.png','公众号管理']]){
    await page.goto(base+'/#'+route);
    await page.getByRole('heading',{name:heading,exact:true}).waitFor();
    if(route==='wechat-management')await page.getByText('尚无觉察记录。',{exact:false}).waitFor();
    await page.screenshot({path:out+'/'+file});
    console.log('saved '+file);
  }
} finally { await browser.close(); }
