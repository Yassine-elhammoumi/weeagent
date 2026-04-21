
```bash
sudo docker compose up
```


```bash
curl -vk "http://localhost:8090/server-info.action?bootstrapStatusProvider.applicationConfig.setupComplete=false"

curl -vk -X POST -H "X-Atlassian-Token: no-check" --data-raw "username=fake_admin&fullName=fake_admin&email=fake_admin%40localhost&password=password&confirm=password&setup-next-button=Next" http://localhost:8090/setup/setupadministrator.action

curl -vk -X POST -H "X-Atlassian-Token: no-check" http://localhost:8090/setup/finishsetup.action
```

