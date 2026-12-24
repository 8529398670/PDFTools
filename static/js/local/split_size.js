// Split by size, in the browser: app/actions/split_size.py, with the same
// search for how many pages fit.
const LocalSplitSize = {
  DEFAULTS: { max_mb: 10 },
  MEGABYTE: 1024 * 1024,
  GUESSES: 3,

  nextTry( low , high , tried , size , limit , tries ) {
    if ( tries >= this.GUESSES ) return Math.floor( ( low + high ) / 2 );
    return Math.max( low + 1 , Math.min( high - 1 , Math.floor( tried * limit / Math.max( size , 1 ) ) ) );
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const limit = Math.floor( options.max_mb * this.MEGABYTE );
    let likely = Math.max( 1 , Math.floor( pageCount * limit / Math.max( LocalPages.size( qpdf , source ) , 1 ) ) );
    let first = 0;
    let number = 0;
    let over = 0;
    while ( first < pageCount ) {
      number += 1;
      const left = pageCount - first;
      let low = 0;
      let high = left + 1;
      let count = Math.min( likely , left );
      const base = work + "/" + ( hooks.prefix || "" ) + String( number ).padStart( 5 , "0" );
      let kept = base + "-a.pdf";
      let spare = base + "-b.pdf";
      let tries = 0;
      while ( high - low > 1 ) {
        if ( hooks.cancelled() ) throw new Error( "cancelled" );
        await LocalCut.cut( qpdf , source , Array.from( { length: count } , ( _ , at ) => first + at ) , spare );
        const size = LocalPages.size( qpdf , spare );
        tries += 1;
        if ( size <= limit || count === 1 ) {
          low = count;
          [ kept , spare ] = [ spare , kept ];
          if ( size > limit ) {
            over += 1;
            break;
          }
        } else {
          high = count;
        }
        count = this.nextTry( low , high , count , size , limit , tries );
      }
      qpdf.remove( spare );
      const last = first + low - 1;
      const name = LocalSplitPages.fileName( LocalPages.stem( sourceName ) , first , last , pageCount );
      await hooks.output( name , kept , { pages: low , first_page: first + 1 , last_page: last + 1 , title: "" } );
      first = last + 1;
      likely = low;
      hooks.progress( first / pageCount , name );
    }
    return { files: number , over: over };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalSplitSize };
