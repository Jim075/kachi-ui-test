const page = (await taskSpace(config.space)).page(config.page);
await page.click('text=上传本地文件');
await page.click('role:menuitem[name="导入为在线文档"]');
const pending = page.waitForFileChooser({timeout:15000});
await page.click('text=Microsoft Word');
await (await pending).setFiles(config.file);
