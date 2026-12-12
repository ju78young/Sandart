# macOS .dmg 자동 빌드 워크플로

GitHub App 권한에 `workflows` 가 없어 `.github/workflows/` 에 직접 올릴 수 없습니다.
권한이 열리면 아래 두 줄로 제자리에 옮기면 됩니다.

```bash
mkdir -p .github/workflows
git mv tools/github-workflows/build-mac-dmg.yml .github/workflows/build-mac-dmg.yml
git commit -m "macOS .dmg 빌드 워크플로 추가" && git push
```

태그(`v1.0.0`)를 밀면 macos-15(arm64) 러너에서 `.app`+`.dmg` 를 만들어 Release 에 올립니다.
