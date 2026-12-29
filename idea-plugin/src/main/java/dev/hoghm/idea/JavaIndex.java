package dev.hoghm.idea;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.intellij.ide.highlighter.JavaFileType;
import com.intellij.openapi.application.ApplicationInfo;
import com.intellij.openapi.application.ReadAction;
import com.intellij.openapi.editor.Document;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.roots.ProjectFileIndex;
import com.intellij.openapi.vfs.LocalFileSystem;
import com.intellij.openapi.vfs.VirtualFile;
import com.intellij.psi.*;
import com.intellij.psi.search.GlobalSearchScope;
import com.intellij.psi.search.searches.*;
import com.intellij.psi.util.PsiTreeUtil;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.*;
import java.util.*;

/** What has changed in Java files and who uses it, as "Find Usages" would find it. Only names, places and a short sum of the code leave this class. */
final class JavaIndex implements CodeIndex {
    private static final int MOST=300;
    private final Project project;

    JavaIndex(Project project) { this.project=project; }

    @Override public JsonObject concerned(Path before,List<String> files,List<String> names,Path folder) {
        Map<String,String> old=new TreeMap<>();  // of each changed Java file: its text before the work; null: it is new
        for(String f:files) if(f.endsWith(".java")) {
            try { old.put(f,Files.isRegularFile(before.resolve(f))?Files.readString(before.resolve(f)).replace("\r\n","\n"):null); }
            catch(IOException e) { return CodeIndex.no("The file as it was before the work can't be read: "+f); }
        }
        List<VirtualFile> fresh=new ArrayList<>();
        for(String f:old.keySet()) {
            VirtualFile v=LocalFileSystem.getInstance().refreshAndFindFileByNioFile(folder.resolve(f));
            if(v!=null) fresh.add(v);
        }
        com.intellij.openapi.vfs.VfsUtil.markDirtyAndRefresh(false,false,false,fresh.toArray(VirtualFile.EMPTY_ARRAY));  // agents write past IDEA
        return ReadAction.nonBlocking(()->find(old,names,folder)).inSmartMode(project).withDocumentsCommitted(project).executeSynchronously();
    }

    /** An answer about an old text would be wrong without anybody seeing it. */
    private static boolean same(PsiFile known,Path disk) {
        try { return Files.readString(disk).replace("\r\n","\n").replace("\uFEFF","").contentEquals(known.getText()); }
        catch(IOException e) { return true; }  // not UTF-8: IDEA knows its encoding, we don't
    }

    /** One name of a class: all methods that are called so, or a field. */
    private static final class Member {
        final List<PsiMember> now=new ArrayList<>();
        final Map<String,String> before=new TreeMap<>(), after=new TreeMap<>();  // the head of each -> a sum of its code
    }

    private JsonObject find(Map<String,String> old,List<String> names,Path folder) {
        GlobalSearchScope scope=GlobalSearchScope.projectScope(project);
        Map<String,Member> all=new TreeMap<>();
        PsiManager manager=PsiManager.getInstance(project);
        for(var x:old.entrySet()) {
            VirtualFile f=LocalFileSystem.getInstance().findFileByNioFile(folder.resolve(x.getKey()));
            if(f!=null && manager.findFile(f) instanceof PsiJavaFile now && !same(now,folder.resolve(x.getKey()))) return CodeIndex.no(f.getName()+" is not the same in the editor and on the disk: probably you have typed in it while an agent changed it. Look at it in IDEA, save it or load it again, and then check again.");
            if(f!=null && manager.findFile(f) instanceof PsiJavaFile now) members(now,(name,m)->{
                Member a=all.computeIfAbsent(name,k->new Member());
                a.now.add(m);
                a.after.put(head(m),sum(m));
            });
            if(x.getValue()!=null && PsiFileFactory.getInstance(project).createFileFromText("Before.java",JavaFileType.INSTANCE,x.getValue()) instanceof PsiJavaFile was)
                members(was,(name,m)->all.computeIfAbsent(name,k->new Member()).before.put(head(m),sum(m)));
        }
        Map<String,String> what=new TreeMap<>();
        Set<String> changed=new TreeSet<>();
        for(var x:all.entrySet()) {
            Member m=x.getValue();
            if(m.now.isEmpty() || m.before.equals(m.after)) continue;
            changed.add(x.getKey());
            if(!m.before.isEmpty() && !test(m.now.getFirst())) what.put(x.getKey(),m.before.keySet().equals(m.after.keySet())?"changed inside":"other type or parameters");
        }
        for(String name:names) {
            int dot=name.lastIndexOf('.');
            if(dot<1) return CodeIndex.no("“"+name+"” is no full name. It must look like shop.core.Prices.of");
            Member m=all.computeIfAbsent(name,k->new Member());
            if(m.now.isEmpty()) for(PsiClass c:JavaPsiFacade.getInstance(project).findClasses(name.substring(0,dot),scope)) {
                m.now.addAll(List.of(c.findMethodsByName(name.substring(dot+1),false)));
                PsiField field=c.findFieldByName(name.substring(dot+1),false);
                if(field!=null) m.now.add(field);
            }
            if(m.now.isEmpty()) return CodeIndex.no("There is no "+name+" in the sources of this project. Is its folder marked as a source folder?");
            what.putIfAbsent(name,"");
        }
        return answer(what,changed,all,scope,folder);
    }

    private JsonObject answer(Map<String,String> what,Set<String> changed,Map<String,Member> all,GlobalSearchScope scope,Path folder) {
        JsonObject out=new JsonObject();
        out.addProperty("ok",true);
        out.addProperty("ide",ApplicationInfo.getInstance().getFullApplicationName());
        out.addProperty("java",System.getProperty("java.home"));
        JsonArray members=new JsonArray(), names=new JsonArray(), places=new JsonArray();
        changed.forEach(names::add);
        Map<String,JsonObject> found=new LinkedHashMap<>();
        for(var x:what.entrySet()) {
            Member m=all.get(x.getKey());
            JsonObject o=place(x.getKey(),m.now.getFirst(),nameOrSelf(m.now.getFirst()),folder);
            o.addProperty("what",x.getValue());
            members.add(o);
            for(var use:uses(m.now,scope).entrySet()) {
                String name=nameOf(use.getKey());
                if(name.equals(x.getKey()) || found.size()>=MOST) continue;
                found.computeIfAbsent(name,k->{
                    JsonObject c=place(name,use.getKey(),use.getValue(),folder);
                    c.add("of",new JsonArray());
                    JsonArray above=new JsonArray();
                    if(use.getKey() instanceof PsiMethod u && !c.get("test").getAsBoolean())
                        for(var next:uses(List.of(u),scope).entrySet()) if(!test(next.getKey())) above.add(place(nameOf(next.getKey()),next.getKey(),next.getValue(),folder));
                    c.add("usedBy",above);
                    return c;
                }).getAsJsonArray("of").add(x.getKey());
            }
        }
        found.values().forEach(places::add);
        out.add("members",members);
        out.add("changedNames",names);
        out.add("places",places);
        return out;
    }

    /** All methods and fields of a file, also of classes inside classes; not those of classes without a name. */
    private static void members(PsiJavaFile file,java.util.function.BiConsumer<String,PsiMember> take) {
        Deque<PsiClass> todo=new ArrayDeque<>(List.of(file.getClasses()));
        while(!todo.isEmpty()) {
            PsiClass c=todo.pop();
            for(PsiMethod m:c.getMethods()) if(written(m)) take.accept(nameOf(m),m);
            for(PsiField f:c.getFields()) if(written(f)) take.accept(nameOf(f),f);
            todo.addAll(List.of(c.getInnerClasses()));
        }
    }

    /** In the text, and not made by the compiler, like the methods of a record. */
    private static boolean written(PsiMember m) { return m.getTextRange()!=null && !(m instanceof SyntheticElement) && !(m instanceof com.intellij.psi.impl.light.LightElement); }

    /** The type and the parameters, as they are written: the old file isn't part of the project, so its types can't be looked up. */
    private static String head(PsiMember m) {
        if(m instanceof PsiField f) return f.getTypeElement()==null?"":f.getTypeElement().getText();
        PsiMethod x=(PsiMethod)m;
        StringBuilder b=new StringBuilder(x.getReturnTypeElement()==null?"":x.getReturnTypeElement().getText());
        for(PsiParameter p:x.getParameterList().getParameters()) b.append(',').append(p.getTypeElement()==null?"":p.getTypeElement().getText());
        return b.toString().replaceAll("\\s+"," ");
    }

    /** Who uses these methods and fields, and where first. A call through an interface or a class above counts too. */
    private Map<PsiElement,PsiElement> uses(List<? extends PsiMember> members,GlobalSearchScope scope) {
        List<PsiReference> all=new ArrayList<>();
        for(PsiMember m:members) {
            if(m instanceof PsiField f) all.addAll(ReferencesSearch.search(f,scope).findAll());
            if(m instanceof PsiMethod x) {
                all.addAll(MethodReferencesSearch.search(x,scope,true).findAll());
                for(PsiMethod above:x.findDeepestSuperMethods()) if(above.getContainingFile()!=null && above.getContainingFile().getVirtualFile()!=null && scope.contains(above.getContainingFile().getVirtualFile()))
                    all.addAll(MethodReferencesSearch.search(above,scope,true).findAll());
            }
        }
        Map<String,Map.Entry<PsiElement,PsiElement>> out=new TreeMap<>();
        for(PsiReference r:all) {
            PsiElement e=r.getElement();
            if(PsiTreeUtil.getParentOfType(e,PsiImportStatementBase.class,PsiComment.class)!=null) continue;
            PsiElement who=around(e);
            if(!members.contains(who) && out.size()<MOST) out.putIfAbsent(nameOf(who),Map.entry(who,e));
        }
        Map<PsiElement,PsiElement> result=new LinkedHashMap<>();
        for(var x:out.values()) result.put(x.getKey(),x.getValue());
        return result;
    }

    /** The named method, field or class around a place; a lambda or a class without a name belongs to the method that it is in. Another language: its file. */
    private static PsiElement around(PsiElement e) {
        PsiMember m=PsiTreeUtil.getParentOfType(e,PsiMethod.class,PsiField.class,PsiClass.class);
        while(m!=null && (m instanceof PsiClass c?c.getName()==null || c instanceof PsiTypeParameter:m.getContainingClass()==null || m.getContainingClass().getName()==null))
            m=PsiTreeUtil.getParentOfType(m,PsiMethod.class,PsiField.class,PsiClass.class);
        return m==null?e.getContainingFile():m;
    }

    private static String nameOf(PsiElement e) {
        if(e instanceof PsiClass c) return Objects.toString(c.getQualifiedName(),c.getName());
        if(e instanceof PsiMember m && m.getContainingClass()!=null) return nameOf(m.getContainingClass())+"."+m.getName();
        return e instanceof PsiFile f?f.getName():"?";
    }

    private static PsiElement nameOrSelf(PsiElement e) { return e instanceof PsiNameIdentifierOwner n && n.getNameIdentifier()!=null?n.getNameIdentifier():e; }

    private boolean test(PsiElement e) {
        VirtualFile f=e.getContainingFile()==null?null:e.getContainingFile().getOriginalFile().getVirtualFile();
        return f!=null && ProjectFileIndex.getInstance(project).isInTestSourceContent(f);
    }

    private JsonObject place(String name,PsiElement who,PsiElement at,Path folder) {
        PsiFile file=at.getContainingFile();
        Document d=PsiDocumentManager.getInstance(project).getDocument(file);
        Path path=file.getOriginalFile().getVirtualFile().toNioPath();
        JsonObject o=new JsonObject();
        o.addProperty("name",name);
        o.addProperty("file",(path.startsWith(folder)?folder.relativize(path):path).toString().replace('\\','/'));
        o.addProperty("line",d==null?1:d.getLineNumber(at.getTextRange().getStartOffset())+1);
        o.addProperty("code",sum(who));
        o.addProperty("test",test(at));
        return o;
    }

    /** A short sum of the code; comments, spaces and line ends don't count. */
    private static String sum(PsiElement e) {
        try {
            MessageDigest d=MessageDigest.getInstance("SHA-256");
            for(PsiElement x=PsiTreeUtil.firstChild(e);x!=null && PsiTreeUtil.isAncestor(e,x,false);x=PsiTreeUtil.nextLeaf(x))
                if(!(x instanceof PsiWhiteSpace) && PsiTreeUtil.getParentOfType(x,PsiComment.class,false)==null) d.update((x.getText()+" ").getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(d.digest(),0,8);
        } catch(NoSuchAlgorithmException x) { throw new IllegalStateException(x); }
    }
}
