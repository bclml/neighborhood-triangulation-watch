# docs/

`wiki/` is the source of the project's **GitHub Wiki**. GitHub keeps a wiki in a separate git repository, so publish it like this:

```bash
# one-time: on GitHub open the repo's Wiki tab and save any first page
git clone https://github.com/your-org/neighborhood-triangulation-watch.wiki.git
cp -r docs/wiki/* neighborhood-triangulation-watch.wiki/
cd neighborhood-triangulation-watch.wiki && git add -A && git commit -m "Update wiki" && git push
```

Edit pages here, in the main repo, so documentation changes are reviewed with the code they describe.
