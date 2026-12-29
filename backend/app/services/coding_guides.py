"""On-demand DSA learning material, keyed by snapshot title. No grading data."""

GUIDES = {
    "Two Sum": {
        "hints": ["What value would complete the pair?","Remember indices of earlier values."],
        "approach": "Look up target minus the current number before storing its index. This prevents pairing an element with itself and returns indices in increasing order.",
        "time": "O(n) average",
        "space": "O(n)",
        "python": r"""input()
a = list(map(int,input().split()))
n = len(a)
k = int(input())
seen = {}
for i, x in enumerate(a):
    if k-x in seen:
        print(seen[k-x], i)
        break
    seen[x] = i""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        in.readLine();
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        int k=Integer.parseInt(in.readLine().trim());
        Map<Long,Integer> seen = new HashMap<>();
        for(int i=0;i<n;i++){
            long need=k-a[i];
            if(seen.containsKey(need)){
                System.out.println(seen.get(need)+" "+i);
                break;
            }
            seen.put(a[i],i);
        }
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

int main(){
    string header;
    getline(cin,header);
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    int k;
    cin>>k;
    unordered_map<long long,int> seen = {};
    for(int i=0;i<n;i++){
        long long need=k-a[i];
        if(seen.count(need)){
            cout<<seen[need]<<" "<<i;
            break;
        }
        seen[a[i]]=i;
    }
}""",
    },
    "Palindrome Check": {
        "hints": ["Compare opposite ends.","Normalize case before comparing."],
        "approach": "Lowercase the line, then compare it with its reversal. Keep spaces and punctuation in the comparison.",
        "time": "O(n)",
        "space": "O(n)",
        "python": r"""import sys
s = sys.stdin.readline().rstrip("\r\n")
s = s.lower()
print(str(s == s[::-1]).lower())""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        String s=in.readLine();
        if(s==null) s="";
        int n=s.length();
        s = s.toLowerCase(Locale.ROOT);
        System.out.println(s.equals(new StringBuilder(s).reverse().toString()));
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

int main(){
    string s;
    getline(cin,s);
    int n=s.size();
    for(char &c:s) c=tolower((unsigned char)c);
    cout<<boolalpha<<equal(s.begin(),s.end(),s.rbegin());
}""",
    },
    "FizzBuzz": {
        "hints": ["Can two rules apply at once?","Build the output from two independent checks."],
        "approach": "Append Fizz for multiples of three and Buzz for multiples of five. Print the number only if neither check added anything.",
        "time": "O(n)",
        "space": "O(1)",
        "python": r"""n = int(input())
for i in range(1,n+1):
    print("Fizz"*(i%3==0) + "Buzz"*(i%5==0) or i)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        int n=Integer.parseInt(in.readLine().trim());
        for(int i=1;i<=n;i++){
            String word="";
            if(i%3==0) word+="Fizz";
            if(i%5==0) word+="Buzz";
            if(word.isEmpty()) System.out.println(i);
            else System.out.println(word);
        }
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    int n;
    cin>>n;
    for(int i=1;i<=n;i++){
        string word="";
        if(i%3==0) word+="Fizz";
        if(i%5==0) word+="Buzz";
        if(word.empty()) out(i);
        else out(word);
    }
}""",
    },
    "Maximum Subarray Sum": {
        "hints": ["Focus on subarrays ending at one index.","Is the previous sum worth extending?"],
        "approach": "Kadane's algorithm starts fresh whenever the previous sum is negative. Track the largest ending sum, starting with the first element so negative arrays work.",
        "time": "O(n)",
        "space": "O(1)",
        "python": r"""input()
a = list(map(int,input().split()))
n = len(a)
best = end = a[0]
for i in range(1,n):
    end = max(a[i],end+a[i])
    best = max(best,end)
print(best)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        in.readLine();
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        long best=a[0], end=a[0];
        for(int i=1;i<n;i++){
            end=max(a[i],end+a[i]);
            best=max(best,end);
        }
        System.out.println(best);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string header;
    getline(cin,header);
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    long long best=a[0], end=a[0];
    for(int i=1;i<n;i++){
        end=max(a[i],end+a[i]);
        best=max(best,end);
    }
    out(best);
}""",
    },
    "Valid Parentheses": {
        "hints": ["Which opening bracket must close next?","Store the required closers in reverse order."],
        "approach": "Push the matching closer for each opening symbol. Reject a mismatch or an empty stack when closing. At the end no closer may remain.",
        "time": "O(n)",
        "space": "O(n)",
        "python": r"""import sys
s = sys.stdin.readline().rstrip("\r\n")
stack = []
pairs = dict(zip("([{",")]}"))
for c in s:
    if c in pairs:
        stack.append(pairs[c])
    elif not stack or stack.pop()!=c:
        print("false")
        break
else:
    print("false" if stack else "true")""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        String s=in.readLine();
        if(s==null) s="";
        int n=s.length();
        String opens="([{", closes=")]}";
        Deque<Character> stack=new ArrayDeque<>();
        boolean ok=true;
        for(int i=0;i<n;i++){
            char c=s.charAt(i);
            int j=opens.indexOf(c);
            if(j>=0) stack.push(closes.charAt(j));
            else if(stack.isEmpty() || stack.pop()!=c){ ok=false; break; }

        }
        System.out.println(ok && stack.isEmpty() ? "true" : "false");
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string s;
    getline(cin,s);
    int n=s.size();
    string opens="([{", closes=")]}";
    vector<char> stack;
    bool ok=true;
    for(int i=0;i<n;i++){
        char c=s[i];
        int j=opens.find(c)==string::npos ? -1 : (int)opens.find(c);
        if(j>=0) stack.push_back(closes[j]);
        else if(stack.empty() || stack.back()!=c){ ok=false; break; }
        else stack.pop_back();
    }
    out(ok && stack.empty() ? "true" : "false");
}""",
    },
    "Running totals": {
        "hints": ["Compare neighboring outputs.","Carry one sum forward."],
        "approach": "Add each number to the running sum before writing it back. Earlier values are no longer needed.",
        "time": "O(n)",
        "space": "O(1)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
total = 0
for i,x in enumerate(a):
    total += x
    a[i] = total
print(*a)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static void show(long[] values){
        boolean first=true;
        for(long x:values){
            if(!first) System.out.print(" ");
            System.out.print(x);
            first=false;
        }
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        for(int i=1;i<n;i++) a[i]+=a[i-1];
        show(a);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void show(const T& values){
    bool first=true;
    for(auto x:values){
        if(!first) cout<<" ";
        cout<<x;
        first=false;
    }
}
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    for(int i=1;i<n;i++) a[i]+=a[i-1];
    show(a);
}""",
    },
    "Pivot position": {
        "hints": ["What is excluded from both sides?","Derive the right sum from the total."],
        "approach": "Compute the total once. Before adding the current number to the left sum, compare that sum with total minus left minus current. Stop at the first match.",
        "time": "O(n)",
        "space": "O(1)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
total, left = sum(a), 0
for i,x in enumerate(a):
    if left == total-left-x:
        print(i)
        break
    left += x
else:
    print(-1)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        long total=0,left=0;
        for(long x:a) total+=x;
        int pivot=-1;
        for(int i=0;i<n;i++){
            if(left==total-left-a[i]){ pivot=i; break; }
            left+=a[i];
        }
        System.out.println(pivot);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    long long total=0,left=0;
    for(long long x:a) total+=x;
    int pivot=-1;
    for(int i=0;i<n;i++){
        if(left==total-left-a[i]){ pivot=i; break; }
        left+=a[i];
    }
    out(pivot);
}""",
    },
    "Trapped rain": {
        "hints": ["Which wall limits water above a bar?","Precompute the tallest wall to each bar's right."],
        "approach": "Scan backward for suffix maxima, then forward tracking the highest left wall. The shorter wall sets the water level. Subtract the bar height and accumulate.",
        "time": "O(n)",
        "space": "O(n)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
right = a.copy()
for i in range(n-2,-1,-1):
    right[i] = max(right[i],right[i+1])
left = water = 0
for i,x in enumerate(a):
    left = max(left,x)
    water += min(left,right[i])-x
print(water)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        long[] right=a.clone();
        for(int i=n-2;i>=0;i--) right[i]=max(right[i],right[i+1]);
        long left=0, water=0;
        for(int i=0;i<n;i++){
            left=max(left,a[i]);
            water+=min(left,right[i])-a[i];
        }
        System.out.println(water);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    vector<long long> right=a;
    for(int i=n-2;i>=0;i--) right[i]=max(right[i],right[i+1]);
    long long left=0, water=0;
    for(int i=0;i<n;i++){
        left=max(left,a[i]);
        water+=min(left,right[i])-a[i];
    }
    out(water);
}""",
    },
    "Vowel count": {
        "hints": ["Which five letters qualify?","Test each character against a fixed set."],
        "approach": "Visit each character once and increment the count for every vowel, including repeated occurrences.",
        "time": "O(n)",
        "space": "O(1)",
        "python": r"""import sys
s = sys.stdin.readline().rstrip("\r\n")
print(sum(c in "aeiou" for c in s))""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        String s=in.readLine();
        if(s==null) s="";
        int n=s.length();
        int count=0;
        String vowels="aeiou";
        for(int i=0;i<n;i++) if(vowels.indexOf(s.charAt(i))>=0) count++;
        System.out.println(count);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string s;
    getline(cin,s);
    int n=s.size();
    int count=0;
    string vowels="aeiou";
    for(int i=0;i<n;i++) if(vowels.find(s[i])!=string::npos) count++;
    out(count);
}""",
    },
    "First unique letter": {
        "hints": ["Can a later occurrence disqualify a letter?","Use one pass for counts and another for order."],
        "approach": "Count the 26 lowercase letters, then scan the original word for the first count of one. Return -1 if all letters repeat.",
        "time": "O(n)",
        "space": "O(1)",
        "python": r"""import sys
s = sys.stdin.readline().rstrip("\r\n")
from collections import Counter
counts = Counter(s)
print(next((c for c in s if counts[c]==1), -1))""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        String s=in.readLine();
        if(s==null) s="";
        int n=s.length();
        int[] count=new int[26];
        for(int i=0;i<n;i++) count[s.charAt(i)-'a']++;
        int j=0;
        while(j<n && count[s.charAt(j)-'a']!=1) j++;
        if(j==n) System.out.println(-1);
        else System.out.println(s.charAt(j));
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string s;
    getline(cin,s);
    int n=s.size();
    vector<int> count(26);
    for(int i=0;i<n;i++) count[s[i]-'a']++;
    int j=0;
    while(j<n && count[s[j]-'a']!=1) j++;
    if(j==n) out(-1);
    else out(s[j]);
}""",
    },
    "Distinct substring": {
        "hints": ["Maintain a window with no duplicates.","Remember the most recent index of each letter."],
        "approach": "Move the left edge past the last occurrence of each incoming letter, never backward. Record the longest valid window. The alphabet has only 26 letters.",
        "time": "O(n)",
        "space": "O(1)",
        "python": r"""import sys
s = sys.stdin.readline().rstrip("\r\n")
left = best = 0
after = {}
for i,c in enumerate(s):
    left = max(left,after.get(c,0))
    best = max(best,i-left+1)
    after[c] = i+1
print(best)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        String s=in.readLine();
        if(s==null) s="";
        int n=s.length();
        int[] after=new int[26];
        int left=0,best=0;
        for(int i=0;i<n;i++){
            int c=s.charAt(i)-'a';
            left=max(left,after[c]);
            best=max(best,i-left+1);
            after[c]=i+1;
        }
        System.out.println(best);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string s;
    getline(cin,s);
    int n=s.size();
    vector<int> after(26);
    int left=0,best=0;
    for(int i=0;i<n;i++){
        int c=s[i]-'a';
        left=max(left,after[c]);
        best=max(best,i-left+1);
        after[c]=i+1;
    }
    out(best);
}""",
    },
    "First occurrence": {
        "hints": ["Which half can you discard in a sorted array?","Keep searching left even when the middle matches."],
        "approach": "Binary search the half-open range [lo, hi). Discard through mid when its value is < the target. At convergence check that lo holds the target before returning it.",
        "time": "O(log n) search, O(n) including input",
        "space": "O(1)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
k = int(input())
lo, hi = 0, n
while lo < hi:
    mid = (lo+hi)//2
    if a[mid] < k:
        lo = mid+1
    else:
        hi = mid
print(lo if lo<n and a[lo]==k else -1)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        int k=Integer.parseInt(in.readLine().trim());
        int lo=0,hi=n;
        while(lo<hi){
            int mid=(lo+hi)/2;
            if(a[mid]<k) lo=mid+1;
            else hi=mid;
        }
        System.out.println(lo<n && a[lo]==k ? lo : -1);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    int k;
    cin>>k;
    int lo=0,hi=n;
    while(lo<hi){
        int mid=(lo+hi)/2;
        if(a[mid]<k) lo=mid+1;
        else hi=mid;
    }
    out(lo<n && a[lo]==k ? lo : -1);
}""",
    },
    "Upper bound": {
        "hints": ["Which half can you discard in a sorted array?","Equality still belongs on the left of the boundary."],
        "approach": "Binary search the half-open range [lo, hi). Discard through mid when its value is <= the target. At convergence lo is the first larger index or n.",
        "time": "O(log n) search, O(n) including input",
        "space": "O(1)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
k = int(input())
lo, hi = 0, n
while lo < hi:
    mid = (lo+hi)//2
    if a[mid] <= k:
        lo = mid+1
    else:
        hi = mid
print(lo)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        int k=Integer.parseInt(in.readLine().trim());
        int lo=0,hi=n;
        while(lo<hi){
            int mid=(lo+hi)/2;
            if(a[mid]<=k) lo=mid+1;
            else hi=mid;
        }
        System.out.println(lo);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    int k;
    cin>>k;
    int lo=0,hi=n;
    while(lo<hi){
        int mid=(lo+hi)/2;
        if(a[mid]<=k) lo=mid+1;
        else hi=mid;
    }
    out(lo);
}""",
    },
    "Minimum shipping capacity": {
        "hints": ["What is the smallest possible capacity for one package?","If a capacity works, every larger one works too."],
        "approach": "Binary search from the heaviest package to total weight S. For each trial fill each day greedily in order. This minimizes days for that limit, so shrink the upper bound when it fits.",
        "time": "O(n log(S+1))",
        "space": "O(1)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
k = int(input())
lo,hi = max(a),sum(a)
while lo<hi:
    mid = (lo+hi)//2
    days,load = 1,0
    for x in a:
        if load+x>mid:
            days += 1
            load = 0
        load += x
    if days<=k:
        hi = mid
    else:
        lo = mid+1
print(lo)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        int k=Integer.parseInt(in.readLine().trim());
        long lo=0,hi=0;
        for(long x:a){ lo=max(lo,x); hi+=x; }
        while(lo<hi){
            long mid=(lo+hi)/2, load=0;
            int days=1;
            for(long x:a){
                if(load+x>mid){ days++; load=0; }
                load+=x;
            }
            if(days<=k) hi=mid;
            else lo=mid+1;
        }
        System.out.println(lo);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    int k;
    cin>>k;
    long long lo=0,hi=0;
    for(long long x:a){ lo=max(lo,x); hi+=x; }
    while(lo<hi){
        long long mid=(lo+hi)/2, load=0;
        int days=1;
        for(long long x:a){
            if(load+x>mid){ days++; load=0; }
            load+=x;
        }
        if(days<=k) hi=mid;
        else lo=mid+1;
    }
    out(lo);
}""",
    },
    "Sort ascending": {
        "hints": ["Duplicates must survive.","The input range is bounded on both sides of zero."],
        "approach": "Counting sort offsets each number by 10000 to index a table of R possible values. Walk the table in order, emitting each value as often as it occurred.",
        "time": "O(n + R)",
        "space": "O(R)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
counts = [0]*20001
for x in a:
    counts[x+10000] += 1
i = 0
for j,c in enumerate(counts):
    for _ in range(c):
        a[i] = j-10000
        i += 1
print(*a)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static void show(long[] values){
        boolean first=true;
        for(long x:values){
            if(!first) System.out.print(" ");
            System.out.print(x);
            first=false;
        }
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        int[] count=new int[20001];
        for(long x:a) count[(int)x+10000]++;
        int i=0;
        for(int j=0;j<20001;j++)
            while(count[j]-->0) a[i++]=j-10000;
        show(a);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void show(const T& values){
    bool first=true;
    for(auto x:values){
        if(!first) cout<<" ";
        cout<<x;
        first=false;
    }
}
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    vector<int> count(20001);
    for(long long x:a) count[(int)x+10000]++;
    int i=0;
    for(int j=0;j<20001;j++)
        while(count[j]-->0) a[i++]=j-10000;
    show(a);
}""",
    },
    "Frequency order": {
        "hints": ["The output has one entry per distinct value.","Use two sorting keys with opposite directions."],
        "approach": "Count each value, then sort the d distinct keys by descending count and ascending value. Hash table lookup takes constant time on average.",
        "time": "O(n + d log d) average",
        "space": "O(d)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
from collections import Counter
freq = Counter(a)
print(*sorted(freq,key=lambda x:(-freq[x],x)))""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static void show(Collection<Long> values){
        boolean first=true;
        for(long x:values){
            if(!first) System.out.print(" ");
            System.out.print(x);
            first=false;
        }
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        Map<Long,Integer> freq=new HashMap<>();
        for(long x:a) freq.merge(x,1,Integer::sum);
        List<Long> keys=new ArrayList<>(freq.keySet());
        keys.sort(Comparator.<Long>comparingInt(freq::get).reversed()
                            .thenComparingLong(x->x));
        show(keys);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void show(const T& values){
    bool first=true;
    for(auto x:values){
        if(!first) cout<<" ";
        cout<<x;
        first=false;
    }
}
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    unordered_map<long long,int> freq;
    for(auto x:a) freq[x]++;
    vector<long long> keys;
    for(auto entry:freq) keys.push_back(entry.first);
    sort(keys.begin(),keys.end(),[&](auto x,auto y){
        if(freq[x]!=freq[y]) return freq[x]>freq[y];
        return x<y;
    });
    show(keys);
}""",
    },
    "Inversion count": {
        "hints": ["Split pairs into internal and cross-half pairs.","While merging sorted halves, count how many left values a smaller right value skips."],
        "approach": "Merge sort recursively counts inversions inside each half. When a right value wins strictly, every unmerged left value forms a cross inversion. Choose the left on ties.",
        "time": "O(n log n)",
        "space": "O(n)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
def count(lo,hi):
    if hi-lo<2:
        return 0
    mid = (lo+hi)//2
    total = count(lo,mid)+count(mid,hi)
    i,j = lo,mid
    merged = []
    while i<mid or j<hi:
        if j==hi or (i<mid and a[i]<=a[j]):
            merged.append(a[i])
            i += 1
        else:
            merged.append(a[j])
            j += 1
            total += mid-i
    a[lo:hi] = merged
    return total
print(count(0,n))""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static long inversions(long[] a,int lo,int hi){
        if(hi-lo<2) return 0;
        int mid=(lo+hi)/2;
        long total=inversions(a,lo,mid)+inversions(a,mid,hi);
        long[] temp=new long[hi-lo];
        int i=lo,j=mid;
        for(int t=0;t<hi-lo;t++){
            if(j==hi || (i<mid && a[i]<=a[j])) temp[t]=a[i++];
            else { temp[t]=a[j++]; total+=mid-i; }
        }
        for(int t=lo;t<hi;t++) a[t]=temp[t-lo];
        return total;
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        System.out.println(inversions(a,0,n));
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
long long inversions(vector<long long>& a,int lo,int hi){
    if(hi-lo<2) return 0;
    int mid=(lo+hi)/2;
    long long total=inversions(a,lo,mid)+inversions(a,mid,hi);
    vector<long long> temp=vector<long long>(hi-lo);
    int i=lo,j=mid;
    for(int t=0;t<hi-lo;t++){
        if(j==hi || (i<mid && a[i]<=a[j])) temp[t]=a[i++];
        else { temp[t]=a[j++]; total+=mid-i; }
    }
    for(int t=lo;t<hi;t++) a[t]=temp[t-lo];
    return total;
}
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    out(inversions(a,0,n));
}""",
    },
    "Reverse a chain": {
        "hints": ["Which link would be lost when you turn an arrow around?","Save the next node before changing the current link."],
        "approach": "Walk along the chain moving each node onto the front of the reversed prefix. The last node visited becomes the new head.",
        "time": "O(n)",
        "space": "O(1) beyond the list",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
class Node:
    def __init__(self,x,next=None):
        self.x,self.next = x,next

head = None
for x in reversed(a):
    head = Node(x,head)
prev = None
while head:
    nxt = head.next
    head.next = prev
    prev,head = head,nxt
head = prev
while head:
    print(head.x,end=" " if head.next else "\n")
    head = head.next""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static class Node {
        long x;
        Node next;
        Node(long v,Node p){ x=v; next=p; }
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        Node head=null;
        for(int i=n-1;i>=0;i--) head=new Node(a[i],head);
        Node prev=null;
        while(head!=null){
            Node next=head.next;
            head.next=prev;
            prev=head;
            head=next;
        }
        head=prev;
        while(head!=null){
            System.out.print(head.x);
            head=head.next;
            if(head!=null) System.out.print(" ");
        }
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void emit(T x){ cout<<x; }
struct Node { long long x; Node* next; };
Node* node(long long x,Node* next){
    static deque<Node> nodes;
    nodes.push_back({x,next});
    return &nodes.back();
}
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    Node* head=nullptr;
    for(int i=n-1;i>=0;i--) head=node(a[i],head);
    Node* prev=nullptr;
    while(head!=nullptr){
        Node* next=head->next;
        head->next=prev;
        prev=head;
        head=next;
    }
    head=prev;
    while(head!=nullptr){
        emit(head->x);
        head=head->next;
        if(head!=nullptr) emit(" ");
    }
}""",
    },
    "Middle node": {
        "hints": ["Try walking at two speeds.","How far has the slower pointer gone when the fast one reaches the end?"],
        "approach": "Start both pointers at the head. Advance one by two links and the other by one. After floor(n/2) moves the slow pointer selects the second middle for even lengths.",
        "time": "O(n)",
        "space": "O(1) beyond the list",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
class Node:
    def __init__(self,x,next=None):
        self.x,self.next = x,next

head = None
for x in reversed(a):
    head = Node(x,head)
slow = fast = head
while fast and fast.next:
    slow = slow.next
    fast = fast.next.next
print(slow.x)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static class Node {
        long x;
        Node next;
        Node(long v,Node p){ x=v; next=p; }
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        Node head=null;
        for(int i=n-1;i>=0;i--) head=new Node(a[i],head);
        Node slow=head;
        Node fast=head;
        while(fast!=null && fast.next!=null){
            slow=slow.next;
            fast=fast.next.next;
        }
        System.out.println(slow.x);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
struct Node { long long x; Node* next; };
Node* node(long long x,Node* next){
    static deque<Node> nodes;
    nodes.push_back({x,next});
    return &nodes.back();
}
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    Node* head=nullptr;
    for(int i=n-1;i>=0;i--) head=node(a[i],head);
    Node* slow=head;
    Node* fast=head;
    while(fast!=nullptr && fast->next!=nullptr){
        slow=slow->next;
        fast=fast->next->next;
    }
    out(slow->x);
}""",
    },
    "Reverse full groups": {
        "hints": ["Check that a complete group exists first.","Remember both the previous tail and the node after the group."],
        "approach": "Use a dummy head. Look ahead k nodes and stop if the group is short. Reverse links toward the following group, reconnect the previous tail, then use the old first node as the next tail.",
        "time": "O(n)",
        "space": "O(1) beyond the list",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
k = int(input())
class Node:
    def __init__(self,x,next=None):
        self.x,self.next = x,next

head = None
for x in reversed(a):
    head = Node(x,head)
dummy = tail = Node(0,head)
while True:
    last = tail
    for _ in range(k):
        last = last.next
        if not last:
            break
    if not last:
        break
    prev,cur = last.next,tail.next
    for _ in range(k):
        nxt = cur.next
        cur.next = prev
        prev,cur = cur,nxt
    first = tail.next
    tail.next = prev
    tail = first
head = dummy.next
while head:
    print(head.x,end=" " if head.next else "\n")
    head = head.next""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static class Node {
        long x;
        Node next;
        Node(long v,Node p){ x=v; next=p; }
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        int k=Integer.parseInt(in.readLine().trim());
        Node head=null;
        for(int i=n-1;i>=0;i--) head=new Node(a[i],head);
        Node dummy=new Node(0,head);
        Node tail=dummy;
        while(true){
            Node last=tail;
            for(int j=0;j<k && last!=null;j++) last=last.next;
            if(last==null) break;
            Node prev=last.next;
            Node cur=tail.next;
            for(int j=0;j<k;j++){
                Node next=cur.next;
                cur.next=prev;
                prev=cur;
                cur=next;
            }
            Node first=tail.next;
            tail.next=prev;
            tail=first;
        }
        head=dummy.next;
        while(head!=null){
            System.out.print(head.x);
            head=head.next;
            if(head!=null) System.out.print(" ");
        }
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void emit(T x){ cout<<x; }
struct Node { long long x; Node* next; };
Node* node(long long x,Node* next){
    static deque<Node> nodes;
    nodes.push_back({x,next});
    return &nodes.back();
}
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    int k;
    cin>>k;
    Node* head=nullptr;
    for(int i=n-1;i>=0;i--) head=node(a[i],head);
    Node* dummy=node(0,head);
    Node* tail=dummy;
    while(true){
        Node* last=tail;
        for(int j=0;j<k && last!=nullptr;j++) last=last->next;
        if(last==nullptr) break;
        Node* prev=last->next;
        Node* cur=tail->next;
        for(int j=0;j<k;j++){
            Node* next=cur->next;
            cur->next=prev;
            prev=cur;
            cur=next;
        }
        Node* first=tail->next;
        tail->next=prev;
        tail=first;
    }
    head=dummy->next;
    while(head!=nullptr){
        emit(head->x);
        head=head->next;
        if(head!=nullptr) emit(" ");
    }
}""",
    },
    "Next greater value": {
        "hints": ["Scan from the right to learn about future values.","A nearer value makes smaller or equal values behind it irrelevant."],
        "approach": "Keep a decreasing stack of candidates. Pop values no larger than the current one. The remaining top is the nearest greater value. Each item enters and leaves at most once.",
        "time": "O(n)",
        "space": "O(n)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
stack = []
for i in range(n-1,-1,-1):
    x = a[i]
    while stack and stack[-1]<=x:
        stack.pop()
    a[i] = stack[-1] if stack else -1
    stack.append(x)
print(*a)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static void show(long[] values){
        boolean first=true;
        for(long x:values){
            if(!first) System.out.print(" ");
            System.out.print(x);
            first=false;
        }
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        long[] stack=new long[n];
        int size=0;
        for(int i=n-1;i>=0;i--){
            long x=a[i];
            while(size>0 && stack[size-1]<=x) size--;
            a[i]=size>0 ? stack[size-1] : -1;
            stack[size++]=x;
        }
        show(a);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void show(const T& values){
    bool first=true;
    for(auto x:values){
        if(!first) cout<<" ";
        cout<<x;
        first=false;
    }
}
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    vector<long long> stack=vector<long long>(n);
    int size=0;
    for(int i=n-1;i>=0;i--){
        long long x=a[i];
        while(size>0 && stack[size-1]<=x) size--;
        a[i]=size>0 ? stack[size-1] : -1;
        stack[size++]=x;
    }
    show(a);
}""",
    },
    "Largest histogram rectangle": {
        "hints": ["Consider each bar as the shortest bar of a rectangle.","A shorter incoming bar fixes a right boundary for taller bars."],
        "approach": "Store indices of nondecreasing heights. Pop taller bars and measure the width from just after the new top to before the current bar. Flush at the end. Each index is popped once.",
        "time": "O(n)",
        "space": "O(n)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
stack = []
best = 0
for i in range(n+1):
    while stack and (i==n or a[stack[-1]]>a[i]):
        height = a[stack.pop()]
        left = stack[-1]+1 if stack else 0
        best = max(best,height*(i-left))
    stack.append(i)
print(best)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        int[] stack=new int[n+1];
        int size=0;
        long best=0;
        for(int i=0;i<=n;i++){
            while(size>0 && (i==n || a[stack[size-1]]>a[i])){
                long height=a[stack[--size]];
                int left=size>0 ? stack[size-1]+1 : 0;
                best=max(best,height*(i-left));
            }
            stack[size++]=i;
        }
        System.out.println(best);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    vector<int> stack(n+1);
    int size=0;
    long long best=0;
    for(int i=0;i<=n;i++){
        while(size>0 && (i==n || a[stack[size-1]]>a[i])){
            long long height=a[stack[--size]];
            int left=size>0 ? stack[size-1]+1 : 0;
            best=max(best,height*(i-left));
        }
        stack[size++]=i;
    }
    out(best);
}""",
    },
    "Service line": {
        "hints": ["Who has waited longest?","Use opposite ends for arrivals and departures."],
        "approach": "Append positive IDs to a FIFO queue. Remove the front on zero only when someone is waiting. Print the remaining queue or EMPTY.",
        "time": "O(n)",
        "space": "O(n)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
from collections import deque
q = deque()
for x in a:
    if x:
        q.append(x)
    elif q:
        q.popleft()
if q:
    print(*q)
else:
    print("EMPTY")""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static void show(Collection<Long> values){
        boolean first=true;
        for(long x:values){
            if(!first) System.out.print(" ");
            System.out.print(x);
            first=false;
        }
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        Deque<Long> q=new ArrayDeque<>();
        for(long x:a){
            if(x>0) q.addLast(x);
            else if(!q.isEmpty()) q.removeFirst();
        }
        if(q.isEmpty()) System.out.println("EMPTY");
        else show(q);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
template<class T> void show(const T& values){
    bool first=true;
    for(auto x:values){
        if(!first) cout<<" ";
        cout<<x;
        first=false;
    }
}
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    deque<long long> q;
    for(long long x:a){
        if(x>0) q.push_back(x);
        else if(!q.empty()) q.pop_front();
    }
    if(q.empty()) out("EMPTY");
    else show(q);
}""",
    },
    "Circular elimination": {
        "hints": ["Write out one round with three people.","Move the first ID before discarding the second."],
        "approach": "Initialize a queue of IDs in order. Rotate the front to the back and discard the new front. Each iteration removes one person until only the survivor remains.",
        "time": "O(n)",
        "space": "O(n)",
        "python": r"""n = int(input())
from collections import deque
q = deque(range(1,n+1))
while len(q)>1:
    q.append(q.popleft())
    q.popleft()
print(q[0])""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        int n=Integer.parseInt(in.readLine().trim());
        Deque<Long> q=new ArrayDeque<>();
        for(long i=1;i<=n;i++) q.addLast(i);
        while(q.size()>1){
            long x=q.getFirst();
            q.removeFirst();
            q.addLast(x);
            q.removeFirst();
        }
        System.out.println(q.getFirst());
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    int n;
    cin>>n;
    deque<long long> q;
    for(long long i=1;i<=n;i++) q.push_back(i);
    while(q.size()>1){
        long long x=q.front();
        q.pop_front();
        q.push_back(x);
        q.pop_front();
    }
    out(q.front());
}""",
    },
    "Window maximum": {
        "hints": ["Store positions to know when values expire.","Remove older values that cannot beat a newer one."],
        "approach": "Maintain indices in decreasing value order in a deque. Expire indices from the front and drop dominated values from the back. The front gives each full window's maximum. Each index is removed at most once.",
        "time": "O(n)",
        "space": "O(k) excluding output",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
k = int(input())
from collections import deque
q = deque()
for i,x in enumerate(a):
    while q and q[0]<=i-k:
        q.popleft()
    while q and a[q[-1]]<=x:
        q.pop()
    q.append(i)
    if i>=k-1:
        print(a[q[0]],end="\n" if i==n-1 else " ")""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        int k=Integer.parseInt(in.readLine().trim());
        Deque<Integer> q=new ArrayDeque<>();
        for(int i=0;i<n;i++){
            while(!q.isEmpty() && q.getFirst()<=i-k) q.removeFirst();
            while(!q.isEmpty() && a[q.getLast()]<=a[i]) q.removeLast();
            q.addLast(i);
            if(i>=k-1){
                if(i>=k) System.out.print(" ");
                System.out.print(a[q.getFirst()]);
            }
        }
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void emit(T x){ cout<<x; }
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    int k;
    cin>>k;
    deque<int> q;
    for(int i=0;i<n;i++){
        while(!q.empty() && q.front()<=i-k) q.pop_front();
        while(!q.empty() && a[q.back()]<=a[i]) q.pop_back();
        q.push_back(i);
        if(i>=k-1){
            if(i>=k) emit(" ");
            emit(a[q.front()]);
        }
    }
}""",
    },
    "Recursive digit sum": {
        "hints": ["How do you isolate the units digit?","Each recursive call should remove one digit."],
        "approach": "Return a single digit directly. Otherwise add the remainder modulo ten to the digit sum of the integer quotient. There is one call per digit d.",
        "time": "O(d)",
        "space": "O(d)",
        "python": r"""n = int(input())
def digits(x):
    if x<10:
        return x
    return x%10 + digits(x//10)
print(digits(n))""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static int digits(int x){
        return x<10 ? x : x%10+digits(x/10);
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        int n=Integer.parseInt(in.readLine().trim());
        System.out.println(digits(n));
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int digits(int x){
    return x<10 ? x : x%10+digits(x/10);
}
int main(){
    int n;
    cin>>n;
    out(digits(n));
}""",
    },
    "Staircase routes": {
        "hints": ["Group routes by the size of the last jump.","Cache answers for smaller staircases."],
        "approach": "Every route ends with a one-step or two-step jump. Add both predecessor counts with one way each for zero and one. Memoization computes each size once.",
        "time": "O(n)",
        "space": "O(n)",
        "python": r"""n = int(input())
from functools import lru_cache
@lru_cache(None)
def ways(x):
    if x<2:
        return 1
    return ways(x-1)+ways(x-2)
print(ways(n))""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static int ways(int x,int[] memo){
        if(x<2) return 1;
        if(memo[x]==0) memo[x]=ways(x-1,memo)+ways(x-2,memo);
        return memo[x];
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        int n=Integer.parseInt(in.readLine().trim());
        int[] memo=new int[n+1];
        System.out.println(ways(n,memo));
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int ways(int x,vector<int>& memo){
    if(x<2) return 1;
    if(memo[x]==0) memo[x]=ways(x-1,memo)+ways(x-2,memo);
    return memo[x];
}
int main(){
    int n;
    cin>>n;
    vector<int> memo(n+1);
    out(ways(n,memo));
}""",
    },
    "Queens placements": {
        "hints": ["Place just one queen in each row.","Represent attacked columns and diagonals with bit masks."],
        "approach": "Backtrack row by row. Remove attacked columns from the full mask, extract one available bit at a time, then shift diagonal attacks for the next row. A full column mask counts one placement. Masks fit one machine word here.",
        "time": "O(n!) upper bound",
        "space": "O(n)",
        "python": r"""n = int(input())
def place(cols,left,right):
    if cols==full:
        return 1
    free = full & ~(cols|left|right)
    total = 0
    while free:
        bit = free & -free
        free -= bit
        total += place(cols|bit,(left|bit)<<1,(right|bit)>>1)
    return total
full = (1<<n)-1
print(place(0,0,0))""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    static int place(int full,int cols,int left,int right){
        if(cols==full) return 1;
        int free=full & ~(cols|left|right), total=0;
        while(free!=0){
            int bit=free & -free;
            free-=bit;
            total+=place(full,cols|bit,(left|bit)<<1,(right|bit)>>1);
        }
        return total;
    }
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        int n=Integer.parseInt(in.readLine().trim());
        System.out.println(place((1<<n)-1,0,0,0));
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int place(int full,int cols,int left,int right){
    if(cols==full) return 1;
    int free=full & ~(cols|left|right), total=0;
    while(free!=0){
        int bit=free & -free;
        free-=bit;
        total+=place(full,cols|bit,(left|bit)<<1,(right|bit)>>1);
    }
    return total;
}
int main(){
    int n;
    cin>>n;
    out(place((1<<n)-1,0,0,0));
}""",
    },
    "Greatest common divisor": {
        "hints": ["Try dividing the larger number by the smaller one.","Which divisors are shared with the remainder?"],
        "approach": "Euclid's algorithm replaces the pair by the second value and the remainder. Common divisors are unchanged. When the remainder reaches zero, the other value is the GCD.",
        "time": "O(log(min(x,y)+1))",
        "space": "O(1)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
x,y = a
while y:
    x,y = y,x%y
print(x)""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        long x=a[0],y=a[1];
        while(y!=0){
            long r=x%y;
            x=y;
            y=r;
        }
        System.out.println(x);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    long long x=a[0],y=a[1];
    while(y!=0){
        long long r=x%y;
        x=y;
        y=r;
    }
    out(x);
}""",
    },
    "Fewest coins": {
        "hints": ["Greedy choices can fail. Consider every possible last coin.","Store the best count for each smaller amount."],
        "approach": "Start with zero coins for zero and an unreachable sentinel for all other amounts. For each amount up to k, try every affordable coin and add one to the best remaining count. An unchanged sentinel means impossible.",
        "time": "O(n k)",
        "space": "O(k)",
        "python": r"""a = list(map(int,input().split()))
n = len(a)
k = int(input())
dp = [0]+[k+1]*k
for i in range(1,k+1):
    for x in a:
        if x<=i:
            dp[i] = min(dp[i],1+dp[i-x])
print(-1 if dp[k]>k else dp[k])""",
        "java": r"""import java.io.*;
import java.util.*;
import static java.lang.Math.*;

public class Main {
    public static void main(String[] args) throws IOException {
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in));
        long[] a=Arrays.stream(in.readLine().trim().split("\\s+"))
                       .mapToLong(Long::parseLong).toArray();
        int n=a.length;
        int k=Integer.parseInt(in.readLine().trim());
        int[] dp=new int[k+1];
        for(int i=1;i<=k;i++){
            dp[i]=k+1;
            for(long x:a) if(x<=i) dp[i]=min(dp[i],1+dp[i-(int)x]);
        }
        System.out.println(dp[k]>k ? -1 : dp[k]);
    }
}""",
        "cpp": r"""#include <bits/stdc++.h>
using namespace std;

template<class T> void out(T x){ cout<<x<<'\n'; }
int main(){
    string line;
    getline(cin,line);
    istringstream row(line);
    vector<long long> a;
    for(long long value;row>>value;) a.push_back(value);
    int n=a.size();
    int k;
    cin>>k;
    vector<int> dp(k+1);
    for(int i=1;i<=k;i++){
        dp[i]=k+1;
        for(long long x:a) if(x<=i) dp[i]=min(dp[i],1+dp[i-(int)x]);
    }
    out(dp[k]>k ? -1 : dp[k]);
}""",
    },
}
